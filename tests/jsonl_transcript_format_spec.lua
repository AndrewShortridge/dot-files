-- Spec for andrew.jsonl.transcript_format: the text of a file's first two
-- records in, one of three answers out: recognised, a session transcript of
-- an unsupported version, or not a session transcript.
--
-- WHAT THIS IS GUARDING
--
-- 1. A file whose first record is a version 3 session header, holding what a
--    real one holds in a real one's order (its type, its version, an id, a
--    timestamp and a working directory), and whose second record is of
--    another type, is recognised; a file whose first record is an object of
--    another type, with no second record, is not a session transcript.
--
-- 2. A file whose first record is a title record as the harness writes it
--    (its type, a format number, the title, sometimes who set it, the time
--    it was updated and spaces that pad it to 256 bytes with its line feed)
--    and whose second record is a version 3 session header is recognised,
--    whether the title is empty, short or fills the record, with or without
--    `source`; a title record followed by a record of another type is not a
--    session transcript, as a title record is never a header itself.
--
-- 3. A version 3 session header that also names its parent session, as a
--    subagent's transcript does, is recognised as the first record and behind
--    a title record, with an answer equal field for field to that of the same
--    header naming no parent: whether it names the parent by the path of the
--    parent's transcript or by a session id, and when it is a forked session's
--    header, which also says what triggered the fork.
--
-- 4. A version 3 session header is recognised from its type and its version
--    alone, as the first record and behind a title record, with the answer
--    of the header of point 1: whether its version is its last key, comes
--    before its type or stands sixth, as in a continued session's header;
--    whether it carries fields of every JSON kind (text, a number, a list,
--    an object, null, true), fields never seen in a real header among them;
--    whether it holds nothing but its type and its version; and whether it
--    has no id, timestamp or working directory.
--
-- 5. A file whose first record is a version 3 session header is recognised,
--    with the answer of the header of point 1, whatever its second record
--    is: a record of another type (a change of thinking level or a notice,
--    as a real transcript has), an object with no type, text that is not
--    valid JSON (a record cut off half-way, plain words), a JSON value that
--    is not an object (a list, text, a number, true, null) or blank; none of
--    them makes recognition raise.
--
-- 6. A file whose second record is a version 3 session header is recognised,
--    with the answer of a title record followed by the same header, whatever
--    object its first record is: an object of a type recognition has never
--    seen, an object with no type, the empty object, or an object of type
--    `title` that lacks a title record's other fields. Recognition rests on
--    the session header alone, as what the harness writes before it may
--    change again.
--
-- 7. A file whose second record is a version 3 session header is recognised,
--    with the answer of a title record followed by the same header, when its
--    first record is not an object at all: any of the second records of
--    point 5 that is not valid JSON, not an object or blank; none of them
--    makes recognition raise. A header among the first two records decides.
--
-- 8. A file with no session header in its first two records is not a
--    session transcript, and the answer carries no version: two objects of
--    other types, two objects with no type, and, first or second, an object
--    of another type with a version of 3 or one with a key named `session`
--    and no type. A version or a `session` key without the type is nothing.
--
-- 9. A file that is one of the logs of what the harness's tools did, which it
--    keeps beside its transcripts, is not a session transcript, with the
--    answer of point 8: a `call` record followed by a `call`, a `change`
--    followed by a `change`, a `call` followed by a `change`, a `change`
--    followed by a `commit`, and a log of one record. Each record holds a
--    real one's fields (a `call`: an agent, a tool, a start, a label and an
--    end; a `change`: a time, an agent, a tool, a path, an edit and a
--    checksum), and recognition names neither type: they have no session
--    header.
--
-- 10. A file whose first two records hold text that is not valid JSON, and
--     no session header, is not a session transcript, with the answer of
--     point 8: plain words followed by a record of another type or by no
--     record; a version 3 session header cut off in the middle of a key,
--     followed by the same; two texts that are both not valid JSON; and an
--     object of another type followed by text that is not valid JSON.
--     Recognition raises nothing and prints nothing for any of them; what
--     the decoder says of such text is not part of the answer.
--
-- 11. A file whose first two records hold a JSON value that is not an
--     object, and no session header, is not a session transcript, with the
--     answer of point 8: a list, a list whose one item is a version 3
--     session header, the text `session`, the number 3, true, false and
--     null, each as the first record followed by a change of model or by no
--     record, and each as the second record behind a change of model. Only
--     an object is a session header, whatever a value holds or spells;
--     recognition raises nothing and prints nothing for any of them.
--
-- 12. A file whose first two records hold an object whose own type is not
--     exactly the text `session`, and no session header, is not a session
--     transcript, with the answer of point 8: a version 3 session header's
--     fields with the type `Session`, `SESSION`, `sessions`, `session_header`,
--     `session` with a space after it or the empty text, or with a type that
--     is a number, null, true, a list holding `session` or an object; the
--     same fields with `kind` set to `session` and no type; and an object,
--     with no type or of type `message`, whose `message` field is a version 3
--     session header. Each is the first record followed by a change of model
--     or by no record, and the second behind a change of model. A type that
--     only resembles `session` is another type, one that is not text is no
--     type, and a header inside a record says nothing about the record;
--     recognition raises nothing and prints nothing for any of them.
--
-- 13. A file whose first two records hold the text of a version 3 session
--     header only inside a string, and no session header, is not a session
--     transcript, with the answer of point 8: a title record whose title is
--     that text, an object of type `message` whose `text` field holds it,
--     and a record that is a JSON string holding it, each as the first
--     record followed by a change of model or by no record, and as the
--     second behind a change of model. The same title record followed by a
--     version 3 session header is recognised, and followed by a version 4
--     header gets the answer of a title record with an empty title. The
--     record's own type decides, never words found in its text; recognition
--     raises nothing and prints nothing for any of them.
--
-- 14. A file with no records is not a session transcript, with the answer
--     of point 8: whether recognition is given neither text, two empty
--     texts, an empty first text and no second (what the buffer of an empty
--     file holds), or two texts of only spaces and tabs. Recognition raises
--     nothing and prints nothing for any of them, though the decoder raises
--     on empty and on blank text.
--
-- 15. A file of one record is answered from that record alone, given no
--     second text (what the buffer of a file of one record holds, with or
--     without a line feed at its end) or an empty one: a version 3 session
--     header is recognised, with the answer of the header of point 1, and
--     an object of another type or a title record is not a session
--     transcript, with the answer of point 8. Recognition raises nothing
--     for any of them, and prints nothing for those it does not recognise.
--
-- 16. A session header after the second record never counts, with the
--     answer of point 8, though the same header as the first record or as
--     the second behind a change of model is recognised: a change of model
--     and a change of thinking level handed over with a version 3 session
--     header as a third argument; a change of model, then a text holding a
--     change of thinking level and that header with a line feed between
--     them; and a text holding a change of model, a change of thinking
--     level and that header with line feeds between them, with no second
--     text. Recognition reads no file and looks for no record inside a text
--     it is given, and it raises nothing and prints nothing for any of them.
--
-- 17. A file whose first record is a version 4 session header is a session
--     transcript of an unsupported version (point 30): the answer carries
--     the number 4, and a header of version 4 holding a real header's other
--     fields gets the same answer as one holding only its type and its
--     version.
--
-- 18. A file whose second record is a version 4 session header, behind a
--     title record or behind a change of model, is a session transcript of
--     an unsupported version: the answer carries the number 4 and equals,
--     field for field, the answer of the same header as the first record.
--     An unsupported header is found in the second record as a supported
--     one is.
--
-- 19. A file whose first record is a session header of any number other
--     than 3 is a session transcript of an unsupported version, and the
--     answer carries that number: an older version (2, 1, 0), a negative
--     one (-3), a larger one (30), a fractional one (3.5) and one just
--     beside 3 (2.999999, 3.000001), and recognition raises nothing and
--     prints nothing for any of them. A version written `1e400`, which the
--     decoder reads as infinity, carries infinity, and one written `NaN`,
--     which it reads as a number not equal to itself, gets the answer of
--     an unsupported version too; recognising either raises nothing.
--
-- 20. A file whose first record is a session header with a type and no
--     version is a session transcript of an unsupported version (point
--     30), so it is never taken for version 3: the answer carries "none" in
--     place of a version. A header with no version holding a real header's
--     other fields gets the same answer as one holding only its type, and
--     as the second record behind a title record the same answer as the
--     first record.
--
-- 21. A file whose first record is a session header whose version is
--     written as text is a session transcript of an unsupported version
--     (point 30), even when the text is `3`: the text `3`, `3.0`, `v3`,
--     `three` and the empty text each give an answer that carries that text
--     as declared, never a number.
--
-- 22. A file whose first record is a session header whose version is null
--     (which the decoder reads as `vim.NIL`, not nil), true, false, a list
--     holding 3 or an object holding a major version of 3 is a session
--     transcript of an unsupported version (point 30): each answer carries
--     "none", as a header with no version does (point 20), never the value
--     declared, so the version an answer carries is always a number or
--     text, and recognising it raises nothing.
--
-- 23. A file whose first two records are both session headers is answered
--     by the first, and the second is then just the record after it: each
--     answer equals that of the first header followed by a change of
--     model. A version 4 header followed by a version 3 one is a session
--     transcript of an unsupported version carrying 4, and a header with no
--     version followed by a version 3 one carries "none", so a file that
--     opens by declaring a format that is not understood is left alone; a
--     version 3 header followed by a version 4 one is recognised, as are
--     two version 3 headers.
--
-- 24. A session header is judged by its value, never by how its text is
--     spelled, and gets the answer of the same header in the harness's own
--     spelling: a version 3 session header written with spaces and tabs
--     around its braces, colons and commas, with its type escaped
--     (`sess\u0069on`), with its keys escaped (`t\u0079pe`, `v\u0065rsion`),
--     or with its version written `3.0`, `3e0` or `30e-1` is recognised, as
--     the first record and behind a title record; a version written `4.0`
--     is a session transcript of an unsupported version carrying 4, and one
--     written `3.5e0` carrying 3.5.
--
-- 25. A record's text may come with its line ending still attached, as a
--     line read from the file itself does, and gets the answer of the same
--     text without it: a version 3 session header ending in a line feed, in
--     a carriage return and a line feed, or in a carriage return alone is
--     recognised, as the first record and behind a title record, also with
--     spaces and tabs before and after it, and so are a title record and a
--     header that both end in one; a version 4 header ending in one is a
--     session transcript of an unsupported version carrying 4, as the first
--     record and behind a title record ending in one. A text that is nothing
--     but a line ending is a blank record: with no header beside it the
--     answer is "not a session transcript", and a version 3 header behind it
--     is recognised; recognition raises nothing and prints nothing for it.
--
-- 26. Recognition never raises, whatever text it is given, and prints
--     nothing: every proper prefix of a version 3 session header, the
--     header cut after each of its bytes and handed over alone, is not a
--     session transcript, and so is a version 3 header the decoder rejects
--     for a NUL byte inside a string, a field of arrays nested 2,000 deep, a
--     comment between two members, single quotes around its keys, a byte
--     order mark before its opening brace or a lone surrogate escape
--     (`\ud800`), alone and followed by a change of model; a header with
--     invalid UTF-8 bytes inside its working directory is answered from its
--     type and version, a version 3 one recognised as the first record and
--     behind a title record and a version 4 one a session transcript of an
--     unsupported version carrying 4; and for a fixed seed, a few hundred
--     texts of random bytes and a few hundred version 3 headers with one
--     byte replaced at random each get one of the three answers, a failure
--     naming the seed.
--
-- 27. An argument that is not text is no record, as nil is: nil, the
--     numbers 3 and 12, true, false, a table holding a session header's
--     type and version 3, a function returning a version 3 session header
--     and `vim.NIL`, as the first argument, the second or both, are not a
--     session transcript beside a change of model or beside one another,
--     with the answer of point 8. Beside a version 3 session header, in
--     either position, the file is recognised, and beside a version 4
--     header or one with no version it is a session transcript of an
--     unsupported version carrying 4 or "none": the number 3 is neither a
--     version nor a record. Recognition raises nothing and prints nothing
--     for any of them.
--
-- 28. A record of four megabytes is answered, as recognition sets no limit
--     on a record's size: an object of another type holding one string of
--     four megabytes is not a session transcript, with the answer of point
--     8, alone and followed by a change of model, and followed by a version
--     3 session header the file is recognised; a version 3 session header
--     made four megabytes long through its working directory is recognised,
--     with the answer of the header of point 1, as the first record and
--     behind a title record. Recognition raises nothing and prints nothing
--     for any of them. What recognising such a record costs is measured by
--     hand and written in the module's header, as the spec counts no time.
--
-- 29. The supported version is one named constant of the module,
--     `SUPPORTED_VERSION`, and it is the number 3, written out here so that
--     a changed constant fails a case.
--
-- 30. The three answers are a closed list of names the module owns,
--     `ANSWER_KINDS`: it holds exactly "recognised", "unsupported_version"
--     and "not_a_session_transcript", each once, written out here so that a
--     renamed or added answer fails a case. Every answer `recognise` gives
--     anywhere in this spec is checked to be named in that list, as the
--     cases reach the module through a stand-in that checks each answer, so
--     an answer's name alone says which of the three it is and no version
--     needs looking at.
--
-- 31. An answer holds which of the three it is, the version for a session
--     transcript of an unsupported version, and nothing of the header. Two
--     version 3 session headers that differ in every field besides their
--     type and version (id, timestamp, working directory, parent session,
--     what triggered the fork, title and who set it) are each recognised,
--     as the first record and behind title records of different titles,
--     with answers holding only that and equal field for field; two version
--     4 headers so differing each carry 4 and nothing else, and two with no
--     version "none" and nothing else. A record of another type holding
--     those fields, and a title record, each followed by a change of model,
--     are not a session transcript, with an answer holding only that. No
--     answer has a metatable, so no field of the header, its decoded record
--     or its text can be read through one.
--
-- 32. The same texts always get the same answer, as recognition keeps
--     nothing between questions and reads nothing of the editor: every
--     question the cases above asked, which the stand-in of point 30 keeps
--     with a copy of the answer it got, is asked again once all of them have
--     been asked and gets an answer equal field for field to the first; so
--     it does when asked once more after a caller has overwritten that
--     answer's name and version and added a field to it, of a second copy of
--     the module loaded by path beside the first, with a buffer named as a
--     JSONL file and holding a session transcript current in a new window
--     and the working directory changed, and with an empty buffer current
--     and the working directory changed again. A version not equal to itself
--     (point 19) matches only another such version. This case must stay the
--     LAST of the spec, directly before `_H.finish()`, as it asks again what
--     every case before it asked: add new cases above it.
--
-- 33. The module makes no editor calls and requires nothing of this config,
--     as it is to be loaded by path inside worker threads (PRDs 08 and 13),
--     where there is no editor to call. Loaded by path and asked every
--     question the cases above asked, directly and not through the
--     stand-in, while the editor's entry points are guarded (the API
--     `vim.api`, the Vimscript functions `vim.fn` and `vim.call`, the
--     commands `vim.cmd`, the options `vim.o`, `vim.go`, `vim.bo`, `vim.wo`,
--     `vim.opt`, `vim.opt_local` and `vim.opt_global`, the variables `vim.g`,
--     `vim.b`, `vim.w`, `vim.t`, `vim.v` and `vim.env`, the scheduling
--     `vim.schedule`, `vim.schedule_wrap`, `vim.defer_fn`, `vim.uv` and
--     `vim.loop`, the notifications `vim.notify`, `vim.notify_once`,
--     `vim.print` and `print`, and the loaders `require`, `dofile` and
--     `loadfile`), it reads, writes and calls none of them, not even inside
--     a `pcall` of its own, so it loads no other module, and
--     `package.loaded` gains nothing; every guard is put back before
--     anything is asserted. Loaded where `vim` holds the JSON decoder and
--     nothing else, it reads no other part of `vim`. Found by its name under
--     the JSONL feature's directory of this checkout, it is the same file as
--     the one loaded by path. Each way, every answer equals field for field
--     the first its question got, as in point 32.
--
-- 34. Recognition works in a worker thread, where point 33 says the module is
--     to be loaded: a function with no upvalues, run through `vim.uv.new_work`
--     and handed the module's path and the record texts as arguments, loads
--     the module there by path with `dofile`, asks it, and hands back which
--     of the three answers it got and the version when there is one as plain
--     values, as a worker thread hands back no table. For a version 3 session
--     header as the first record and behind a title record, a version 4
--     header, a header with no version, one whose version is null and a file
--     that is not a session transcript, the thread's answer equals field for
--     field the main thread's. The case waits for every result on a condition
--     with a time limit, never for a fixed time, and names the file whose
--     result never came or came with no values, which is what an error
--     escaping the thread gives.
--
-- 35. Text outside ASCII in a title record or a session header changes
--     nothing, as recognition reads neither the title nor the working
--     directory: a title record whose title holds accented letters, CJK
--     characters and an emoji, followed by a version 3 session header, is
--     recognised; a version 3 session header whose title and working
--     directory hold them, in the order of a real header holding a title, is
--     recognised with the answer of the header of point 1, as the first
--     record and behind a title record, plain or holding them; and a version
--     4 one is a session transcript of an unsupported version carrying 4. The
--     same characters written as `\u` escapes, the emoji as a surrogate pair,
--     give the same answers. The builder's title record is 256 bytes with its
--     line feed whatever its title holds, counted in bytes as the harness
--     pads it, the escaped title too.
--
-- Run with: nvim --headless -u NONE -l tests/jsonl_transcript_format_spec.lua
--
-- The spec loads the module and its fixtures file,
-- `tests/jsonl_transcript_format_fixtures.lua`, by path from the checkout it
-- is in, never through `stdpath("config")`, and finds the module by its name
-- (point 33) only with that checkout put first on the runtime path, so it
-- tests its own checkout from any working directory, and in a git worktree
-- the worktree's module, not that of `~/.config/nvim`. It needs no script to
-- point it at its checkout, unlike the formatter's spec
-- (`scripts/run-formatter-spec.sh`): run it as above, by any path to it, or
-- with the other specs through `tests/run_all.lua`. A scratch copy holding
-- only the module, `tests/spec_helper.lua`, the fixtures file and this spec,
-- each in its place, runs as well, which is how to see a case fail against a
-- deliberately broken module. Every record is written by the builder of the
-- fixtures file; nothing is copied from a real transcript.

local spec_directory = (debug.getinfo(1, "S").source:gsub("^@", "")):match("^(.*)[/\\]") or "."
---@type SpecHelper
local _H = dofile(spec_directory .. "/spec_helper.lua")
local test, assert_eq = _H.test, _H.assert_eq

-- Made absolute: a relative path is resolved against the working directory of
-- the moment, which a case may change, on the main thread as in a worker one.
---@type string
local module_path =
  vim.fn.fnamemodify(spec_directory .. "/../lua/andrew/jsonl/transcript_format.lua", ":p")
---@module "andrew.jsonl.transcript_format"
local module_as_loaded = dofile(module_path)

--- One question a case asked the module through the stand-in below: the
--- arguments as handed over, `n` of them, and a copy of the answer taken
--- when it was given, so that what a case later does to that answer changes
--- nothing here.
---@class TranscriptFormatQuestion
---@field arguments { n: integer, [integer]: any }
---@field answer TranscriptFormatAnswer

--- Every question the cases asked, in the order they asked it (point 32).
---@type TranscriptFormatQuestion[]
local questions_asked = {}

--- The module as the cases reach it: its own fields, except that every
--- answer `recognise` gives is first checked to be named in `ANSWER_KINDS`
--- (point 30) and the question is then kept in `questions_asked`. The record
--- texts are handed over as given, however many and of whatever type.
---@module "andrew.jsonl.transcript_format"
local transcript_format = setmetatable({
  ---@param ... any
  ---@return TranscriptFormatAnswer
  recognise = function(...)
    local answer = module_as_loaded.recognise(...)
    _H.assert_true(
      vim.list_contains(module_as_loaded.ANSWER_KINDS, answer.kind),
      "an answer named in ANSWER_KINDS: " .. vim.inspect(answer)
    )
    questions_asked[#questions_asked + 1] =
      { arguments = { n = select("#", ...), ... }, answer = vim.deepcopy(answer) }
    return answer
  end,
}, { __index = module_as_loaded })

---@type TranscriptRecordBuilder
local records = dofile(spec_directory .. "/jsonl_transcript_format_fixtures.lua")

--- JSON values that are not objects, each of another kind: a list, text, a
--- number, true and null.
---@type { description: string, text: string }[]
local json_values_that_are_not_objects = {
  { description = "a list", text = "[1,2]" },
  { description = "the text session", text = '"session"' },
  { description = "the number 3", text = "3" },
  { description = "true", text = "true" },
  { description = "null", text = "null" },
}

--- Record texts that are not objects: text that is not valid JSON, a JSON
--- value that is not an object, and blank text.
---@type { description: string, text: string }[]
local record_texts_that_are_not_objects = {
  {
    description = "text that is not valid JSON: a change of model cut off half-way",
    text = records.model_change():sub(1, 40),
  },
  { description = "text that is not valid JSON: plain words", text = "not JSON" },
}
for _, value in ipairs(json_values_that_are_not_objects) do
  record_texts_that_are_not_objects[#record_texts_that_are_not_objects + 1] = {
    description = "a JSON value that is not an object: " .. value.description,
    text = value.text,
  }
end
vim.list_extend(record_texts_that_are_not_objects, {
  { description = "blank: spaces", text = "   " },
  { description = "blank: a tab", text = "\t" },
})

--- The answer to the given record texts, however many are handed over,
--- checked to come without raising and without printing anything: neither
--- an error message (`:help v:errmsg`) nor anything in the message history.
---@param description string
---@param ... string?
---@return TranscriptFormatAnswer
local function answer_without_raising_or_printing(description, ...)
  vim.cmd("messages clear")
  vim.v.errmsg = ""
  local is_answered, answer = pcall(transcript_format.recognise, ...)
  _H.assert_true(is_answered, description .. ": raised " .. tostring(answer))
  assert_eq(vim.v.errmsg, "", description .. ": error message:")
  assert_eq(vim.fn.execute("messages"), "", description .. ": message history:")
  return answer
end

--- Checks that a version 3 session header is recognised as the first record
--- and behind a title record, raising nothing and printing nothing, as
--- `answer_without_raising_or_printing` checks, each answer equal field for
--- field to that of the header of point 1 in the same place.
---@param header string
---@param description string
local function assert_recognised_like_the_plain_header(header, description)
  local title_record = records.title_record("")
  local as_the_first_record = description .. ", as the first record"
  local answer =
    answer_without_raising_or_printing(as_the_first_record, header, records.model_change())
  assert_eq(answer.kind, "recognised", as_the_first_record)
  _H.assert_deep_eq(
    answer,
    transcript_format.recognise(records.session_header(3), records.model_change()),
    as_the_first_record
  )
  local behind_a_title_record = description .. ", behind a title record"
  answer = answer_without_raising_or_printing(behind_a_title_record, title_record, header)
  assert_eq(answer.kind, "recognised", behind_a_title_record)
  _H.assert_deep_eq(
    answer,
    transcript_format.recognise(title_record, records.session_header(3)),
    behind_a_title_record
  )
end

--- Checks that recognising the two record texts raises nothing and gives
--- the answer "recognised", equal field for field to the expected one.
---@param first_record_text string
---@param second_record_text string?
---@param expected_answer TranscriptFormatAnswer
---@param description string
local function assert_recognised_without_raising(
  first_record_text,
  second_record_text,
  expected_answer,
  description
)
  local is_answered, answer =
    pcall(transcript_format.recognise, first_record_text, second_record_text)
  _H.assert_true(is_answered, description .. ": raised " .. tostring(answer))
  assert_eq(answer.kind, "recognised", description)
  _H.assert_deep_eq(answer, expected_answer, description)
end

--- A file as recognition is handed it: a description and the text of its
--- first two records, either absent when the file has no such record.
---@class TranscriptFileRecords
---@field description string
---@field first string?
---@field second string?

--- Checks that recognising the given record texts, however many are handed
--- over, gives the expected answer field for field, raising nothing and
--- printing nothing, as `answer_without_raising_or_printing` checks.
---@param expected_answer TranscriptFormatAnswer
---@param description string
---@param ... string?
local function assert_answered(expected_answer, description, ...)
  _H.assert_deep_eq(
    answer_without_raising_or_printing(description, ...),
    expected_answer,
    description
  )
end

--- Checks that recognising the given record texts, however many are handed
--- over, gives the answer "not a session transcript", that the answer
--- carries no version, and that recognising them raises nothing and prints
--- nothing, as `assert_answered` checks.
---@param description string
---@param ... string?
local function assert_answered_not_a_session_transcript(description, ...)
  assert_answered({ kind = "not_a_session_transcript" }, description, ...)
end

--- Checks that each file's first two records give the answer "not a
--- session transcript", as `assert_answered_not_a_session_transcript` does.
---@param files TranscriptFileRecords[]
local function assert_not_a_session_transcript(files)
  for _, file in ipairs(files) do
    assert_answered_not_a_session_transcript(file.description, file.first, file.second)
  end
end

--- Adds the three files that hold the record text beside a change of model
--- and no session header: the text followed by a change of model, the text
--- with no second record, and a change of model followed by the text.
---@param files TranscriptFileRecords[]
---@param description string
---@param text string
local function add_files_holding(files, description, text)
  local change_of_model = records.model_change()
  files[#files + 1] = {
    description = description .. ", then a change of model",
    first = text,
    second = change_of_model,
  }
  files[#files + 1] = { description = description .. ", with no second record", first = text }
  files[#files + 1] = {
    description = "a change of model, then " .. description,
    first = change_of_model,
    second = text,
  }
end

--- Checks that each answer equals, field for field, the first answer its
--- question got; a version not equal to itself (NaN, point 19) matches
--- only another such version. A failure names the question by its place
--- among those asked and shows the start of its arguments, written out
--- only then, as some of them are four megabytes long (point 28).
---@param answers TranscriptFormatAnswer[]
---@param description string
local function assert_first_answers(answers, description)
  for question_number, question in ipairs(questions_asked) do
    local answer = answers[question_number]
    local first_answer = question.answer
    ---@type boolean
    local is_equal
    if first_answer.version == first_answer.version then
      is_equal = _H.deep_equal(answer, first_answer)
    else
      is_equal = answer.version ~= answer.version
        and _H.deep_equal(
          vim.tbl_extend("force", answer, { version = "not equal to itself" }),
          vim.tbl_extend("force", first_answer, { version = "not equal to itself" })
        )
    end
    if not is_equal then
      error(
        string.format(
          "%s, question %d of %d, asked with %s: expected %s, got %s",
          description,
          question_number,
          #questions_asked,
          vim.inspect(question.arguments):sub(1, 300),
          vim.inspect(first_answer),
          vim.inspect(answer)
        )
      )
    end
  end
end

--- Every question's answer from the given `recognise`, in the order the
--- cases asked them. Give it the module's own `recognise` or one that asks
--- it directly, never the stand-in's: asking through the stand-in adds a
--- question to the list being asked, and the loop would never end.
---@param recognise fun(...: any): TranscriptFormatAnswer
---@return TranscriptFormatAnswer[]
local function answers_from(recognise)
  ---@type TranscriptFormatAnswer[]
  local answers = {}
  for question_number, question in ipairs(questions_asked) do
    local arguments = question.arguments
    answers[question_number] = recognise(unpack(arguments, 1, arguments.n))
  end
  return answers
end

test(
  "a version 3 session header in the first record is recognised, "
    .. "and an object of another type with no second record is not a session transcript",
  function()
    assert_eq(
      transcript_format.recognise(records.session_header(3), records.model_change()).kind,
      "recognised"
    )
    assert_eq(
      transcript_format.recognise(records.model_change(), nil).kind,
      "not_a_session_transcript"
    )
  end
)

test(
  "a title record followed by a version 3 session header is recognised whatever its title, "
    .. "and a title record followed by a record of another type is not a session transcript",
  function()
    ---@type { title: string, source: "auto"|"user"|nil, fills_the_record: boolean? }[]
    local title_records = {
      { title = "" },
      { title = "", source = "user" },
      { title = "A short title", source = "auto" },
      { title = string.rep("x", 174), fills_the_record = true },
      { title = string.rep("x", 158), source = "auto", fills_the_record = true },
    }
    for _, title_record in ipairs(title_records) do
      local text = records.title_record(title_record.title, title_record.source)
      local description = string.format(
        "title record with a %d-byte title and source %s",
        #title_record.title,
        title_record.source or "absent"
      )
      assert_eq(#text + 1, 256, description .. ": bytes with its line feed")
      if title_record.fills_the_record then
        _H.assert_match(text, '"pad":""}$', description .. ": the title fills the record")
      end
      assert_eq(
        transcript_format.recognise(text, records.session_header(3)).kind,
        "recognised",
        description .. ", then a version 3 session header"
      )
      assert_eq(
        transcript_format.recognise(text, records.model_change()).kind,
        "not_a_session_transcript",
        description .. ", then a change of model"
      )
    end
  end
)

test(
  "a version 3 session header that names a parent session is recognised as the first record "
    .. "and behind a title record, with the answer of the same header naming none",
  function()
    local parent_id = "00000000-0000-4000-8000-000000000000"
    local parent_path = records.parent_session_file()
    ---@type { description: string, parent: SessionHeaderParent }[]
    local named_parents = {
      { description = "named by the path of its transcript", parent = { session = parent_path } },
      { description = "named by its session id", parent = { session = parent_id } },
      {
        description = "named by the path of its transcript, in a forked session's header",
        parent = { session = parent_path, fork_trigger = "example" },
      },
    }
    for _, named_parent in ipairs(named_parents) do
      assert_recognised_like_the_plain_header(
        records.session_header(3, named_parent.parent),
        "a version 3 session header with its parent " .. named_parent.description
      )
    end
  end
)

test(
  "a version 3 session header is recognised from its type and its version alone, "
    .. "wherever they stand among its keys and whatever stands beside them",
  function()
    local sessions_directory = "/home/someone/.omp/agent/sessions/-home-someone-projects-example/"
    local earlier_session_file = records.parent_session_file()
    local earliest_session_file = sessions_directory
      .. "2026-01-01T03-04-05-678Z_00000000-0000-4000-8000-00000000000f.jsonl"
    -- The fields of the header of point 1, to be put in other orders.
    local field = records.session_header_fields(3)
    ---@type { description: string, fields: [string, any][] }[]
    local headers = {
      {
        description = "whose version is its last key",
        fields = { field.type, field.id, field.timestamp, field.cwd, field.version },
      },
      {
        description = "whose version comes before its type",
        fields = { field.version, field.type, field.id, field.timestamp, field.cwd },
      },
      {
        description = "whose version is its sixth key, as in a continued session's header",
        fields = {
          field.type,
          field.id,
          field.timestamp,
          { "parentSession", earlier_session_file },
          { "continuationOf", earlier_session_file },
          field.version,
          field.cwd,
          { "title", "A short title" },
          { "titleSource", "auto" },
          { "providerPromptCacheKey", "example-cache-key" },
        },
      },
      {
        description = "carrying extra fields of every JSON kind",
        fields = {
          field.type,
          field.version,
          field.id,
          field.timestamp,
          field.cwd,
          { "previousSessionFiles", { earliest_session_file, earlier_session_file } },
          { "exampleText", "example" },
          { "exampleNumber", 42 },
          { "exampleObject", { example = "value" } },
          { "exampleNull", vim.NIL },
          { "exampleTrue", true },
        },
      },
      {
        description = "holding nothing but its type and its version",
        fields = { field.type, field.version },
      },
      {
        description = "without an id, a timestamp or a working directory",
        fields = {
          field.type,
          field.version,
          { "title", "A short title" },
          { "titleSource", "user" },
        },
      },
    }
    for _, header in ipairs(headers) do
      assert_recognised_like_the_plain_header(
        records.object(header.fields),
        "a version 3 session header " .. header.description
      )
    end
  end
)

test(
  "a version 3 session header in the first record is recognised, without raising, "
    .. "whatever its second record is",
  function()
    ---@type { description: string, text: string }[]
    local second_records_that_are_objects = {
      {
        description = "a record of another type: a change of thinking level",
        text = records.thinking_level_change(),
      },
      {
        description = "a record of another type: a notice",
        text = records.object({
          { "type", "custom_message" },
          { "customType", "example" },
          { "content", "An example notice" },
          { "display", true },
          { "attribution", "example" },
          { "id", "0000000b" },
          { "parentId", vim.NIL },
          { "timestamp", "2026-01-02T03:04:05.700Z" },
        }),
      },
      { description = "an object with no type", text = records.object({ { "id", "0000000b" } }) },
    }
    local header = records.session_header(3)
    local answer_of_point_1 = transcript_format.recognise(header, records.model_change())
    for _, second_records in ipairs({
      second_records_that_are_objects,
      record_texts_that_are_not_objects,
    }) do
      for _, second_record in ipairs(second_records) do
        assert_recognised_without_raising(
          header,
          second_record.text,
          answer_of_point_1,
          "a version 3 session header, then " .. second_record.description
        )
      end
    end
  end
)

test(
  "a version 3 session header in the second record is recognised whatever object the first is, "
    .. "with the answer of a title record followed by the same header",
  function()
    ---@type { description: string, text: string }[]
    local first_records = {
      {
        description = "an object of a type recognition has never seen",
        text = records.object({ { "type", "example_kind" }, { "id", "0000000a" } }),
      },
      { description = "an object with no type", text = records.object({ { "id", "0000000a" } }) },
      { description = "the empty object", text = records.object({}) },
      {
        description = "an object of type title that lacks a title record's other fields",
        text = records.object({ { "type", "title" } }),
      },
    }
    local header = records.session_header(3)
    local answer_behind_a_title_record =
      transcript_format.recognise(records.title_record(""), header)
    for _, first_record in ipairs(first_records) do
      local description = first_record.description .. ", then a version 3 session header"
      local answer = transcript_format.recognise(first_record.text, header)
      assert_eq(answer.kind, "recognised", description)
      _H.assert_deep_eq(answer, answer_behind_a_title_record, description)
    end
  end
)

test(
  "a version 3 session header in the second record is recognised, without raising, "
    .. "when the first record is not an object, with the answer of a title record before it",
  function()
    local header = records.session_header(3)
    local answer_behind_a_title_record =
      transcript_format.recognise(records.title_record(""), header)
    for _, first_record in ipairs(record_texts_that_are_not_objects) do
      assert_recognised_without_raising(
        first_record.text,
        header,
        answer_behind_a_title_record,
        first_record.description .. ", then a version 3 session header"
      )
    end
  end
)

test(
  "a file with no session header in its first two records is not a session transcript, "
    .. "whatever objects they are, and the answer carries no version",
  function()
    local change_of_thinking_level = records.thinking_level_change()
    local version_3_without_the_type =
      records.object({ { "type", "model_change" }, { "version", 3 } })
    local session_key_without_the_type =
      records.object({ { "session", "session" }, { "version", 3 } })
    ---@type TranscriptFileRecords[]
    local files = {
      {
        description = "two objects of other types",
        first = records.model_change(),
        second = change_of_thinking_level,
      },
      {
        description = "two objects with no type",
        first = records.object({ { "id", 1 }, { "name", "a" } }),
        second = records.object({ { "id", 2 }, { "name", "b" } }),
      },
      {
        description = "an object of another type with a version of 3, then another type",
        first = version_3_without_the_type,
        second = change_of_thinking_level,
      },
      {
        description = "another type, then an object of another type with a version of 3",
        first = change_of_thinking_level,
        second = version_3_without_the_type,
      },
      {
        description = "an object with a key named session and no type, then another type",
        first = session_key_without_the_type,
        second = change_of_thinking_level,
      },
      {
        description = "another type, then an object with a key named session and no type",
        first = change_of_thinking_level,
        second = session_key_without_the_type,
      },
    }
    assert_not_a_session_transcript(files)
  end
)

test(
  "a log of what the harness's tools did, kept beside its transcripts, is not a session "
    .. "transcript, and the answer carries no version",
  function()
    local call = records.call_record()
    local change = records.change_record()
    local commit = records.object({
      { "type", "commit" },
      { "at", 1767323046000 },
      { "agent", "example-agent" },
      { "sha", string.rep("0", 40) },
      { "paths", { "/home/someone/projects/example/example.lua" } },
    })
    ---@type TranscriptFileRecords[]
    local files = {
      { description = "a call record, then a call record", first = call, second = call },
      { description = "a change record, then a change record", first = change, second = change },
      { description = "a call record, then a change record", first = call, second = change },
      { description = "a change record, then a commit record", first = change, second = commit },
      { description = "a log of one record: a call record", first = call },
      { description = "a log of one record: a change record", first = change },
    }
    assert_not_a_session_transcript(files)
  end
)

test(
  "a file whose first two records hold text that is not valid JSON, and no session header, "
    .. "is not a session transcript, and recognising it raises and prints nothing",
  function()
    local plain_words = "not JSON"
    local session_header = records.session_header(3)
    local _, end_of_vers = session_header:find('"vers', 1, true)
    local header_cut_in_a_key =
      session_header:sub(1, assert(end_of_vers, "a version 3 session header holds its key version"))
    ---@type TranscriptFileRecords[]
    local files = {
      {
        description = "plain words, then a session header cut off in a key",
        first = plain_words,
        second = header_cut_in_a_key,
      },
      {
        description = "a session header cut off in a key, then plain words",
        first = header_cut_in_a_key,
        second = plain_words,
      },
    }
    add_files_holding(files, "plain words", plain_words)
    add_files_holding(files, "a session header cut off in a key", header_cut_in_a_key)
    assert_not_a_session_transcript(files)
  end
)

test(
  "a JSON value that is not an object is not a session header, first or second, even when it "
    .. "holds or spells one, and recognising it raises and prints nothing",
  function()
    ---@type { description: string, text: string }[]
    local other_values_that_are_not_objects = {
      {
        description = "a list whose one item is a version 3 session header",
        text = "[" .. records.session_header(3) .. "]",
      },
      { description = "false", text = "false" },
    }
    ---@type TranscriptFileRecords[]
    local files = {}
    for _, values in ipairs({
      json_values_that_are_not_objects,
      other_values_that_are_not_objects,
    }) do
      for _, value in ipairs(values) do
        add_files_holding(files, value.description, value.text)
      end
    end
    assert_not_a_session_transcript(files)
  end
)

test(
  "an object whose own type is not exactly the text session is not a session header, first or "
    .. "second, nor is one with a kind of session or a session header in its message field",
  function()
    local field = records.session_header_fields(3)
    --- A version 3 session header's fields in a header's order, with the
    --- given field first, where a header's type stands.
    ---@param leading_field [string, any]
    ---@return string
    local function header_fields_after(leading_field)
      return records.object({
        leading_field,
        field.version,
        field.id,
        field.timestamp,
        field.cwd,
      })
    end
    assert_eq(
      transcript_format.recognise(header_fields_after(field.type)).kind,
      "recognised",
      "the same fields with the type session"
    )
    ---@type { description: string, value: any }[]
    local types_that_are_not_session = {
      { description = "Session", value = "Session" },
      { description = "SESSION", value = "SESSION" },
      { description = "sessions", value = "sessions" },
      { description = "session_header", value = "session_header" },
      { description = "session with a space after it", value = "session " },
      { description = "the empty text", value = "" },
      { description = "the number 3", value = 3 },
      { description = "null", value = vim.NIL },
      { description = "true", value = true },
      { description = "a list holding session", value = { "session" } },
      { description = "an object of type session", value = { type = "session" } },
    }
    ---@type TranscriptFileRecords[]
    local files = {}
    for _, type_that_is_not_session in ipairs(types_that_are_not_session) do
      add_files_holding(
        files,
        "a version 3 session header's fields with the type " .. type_that_is_not_session.description,
        header_fields_after({ "type", type_that_is_not_session.value })
      )
    end
    add_files_holding(
      files,
      "a version 3 session header's fields with a kind of session and no type",
      header_fields_after({ "kind", "session" })
    )
    add_files_holding(
      files,
      "an object with no type whose message field is a version 3 session header",
      '{"message":' .. records.session_header(3) .. "}"
    )
    add_files_holding(
      files,
      "an object of type message whose message field is a version 3 session header",
      '{"type":"message","message":' .. records.session_header(3) .. "}"
    )
    assert_not_a_session_transcript(files)
  end
)

test(
  "the text of a session header inside a string is not a session header, first or second, "
    .. "and a title holding it changes nothing about the header behind it",
  function()
    local header_text = records.session_header(3)
    assert_eq(
      transcript_format.recognise(header_text).kind,
      "recognised",
      "the quoted text as a record of its own"
    )
    local title_record_holding_a_header = records.title_record(header_text)
    assert_eq(
      #title_record_holding_a_header + 1,
      256,
      "the title record's bytes with its line feed"
    )
    ---@type TranscriptFileRecords[]
    local files = {}
    add_files_holding(
      files,
      "a title record whose title is the text of a version 3 session header",
      title_record_holding_a_header
    )
    add_files_holding(
      files,
      "an object of type message whose text field is the text of a version 3 session header",
      records.object({ { "type", "message" }, { "text", header_text } })
    )
    add_files_holding(
      files,
      "a JSON string holding the text of a version 3 session header",
      vim.json.encode(header_text)
    )
    assert_not_a_session_transcript(files)
    local plain_title_record = records.title_record("")
    assert_recognised_without_raising(
      title_record_holding_a_header,
      header_text,
      transcript_format.recognise(plain_title_record, header_text),
      "that title record, then a version 3 session header"
    )
    _H.assert_deep_eq(
      transcript_format.recognise(title_record_holding_a_header, records.session_header(4)),
      transcript_format.recognise(plain_title_record, records.session_header(4)),
      "that title record, then a version 4 session header"
    )
  end
)

test(
  "a file with no records is not a session transcript, given neither text, empty texts or texts "
    .. "of only spaces and tabs, and recognising it raises and prints nothing",
  function()
    assert_answered_not_a_session_transcript("neither text given")
    ---@type TranscriptFileRecords[]
    local files = {
      { description = "neither text" },
      { description = "two empty texts", first = "", second = "" },
      { description = "an empty first text and no second", first = "" },
      { description = "two texts of only spaces and tabs", first = " \t ", second = "\t  " },
    }
    assert_not_a_session_transcript(files)
  end
)

test(
  "a file of one record is answered from that record alone: a version 3 session header is "
    .. "recognised, and an object of another type or a title record is not a session transcript",
  function()
    local header = records.session_header(3)
    local answer_of_point_1 = transcript_format.recognise(header, records.model_change())
    assert_recognised_without_raising(
      header,
      nil,
      answer_of_point_1,
      "a version 3 session header, with no second text"
    )
    assert_recognised_without_raising(
      header,
      "",
      answer_of_point_1,
      "a version 3 session header, then an empty text"
    )
    local change_of_model = records.model_change()
    local title_record = records.title_record("")
    ---@type TranscriptFileRecords[]
    local files = {
      { description = "a change of model, with no second text", first = change_of_model },
      {
        description = "a change of model, then an empty text",
        first = change_of_model,
        second = "",
      },
      { description = "a title record, with no second text", first = title_record },
      { description = "a title record, then an empty text", first = title_record, second = "" },
    }
    assert_not_a_session_transcript(files)
  end
)

test(
  "a session header after the second record never counts, handed over as a third argument or "
    .. "as a later record inside one of the two texts, and recognising it raises nothing",
  function()
    local header = records.session_header(3)
    local change_of_model = records.model_change()
    local change_of_thinking_level = records.thinking_level_change()
    local answer_of_point_1 = transcript_format.recognise(header, change_of_model)
    assert_recognised_without_raising(
      change_of_model,
      header,
      answer_of_point_1,
      "a change of model, then a version 3 session header"
    )
    -- Through the helper's pcall: a direct call with a third argument is the
    -- redundant-parameter warning of lua_ls, and a caller that hands one over
    -- must still get an answer.
    assert_answered_not_a_session_transcript(
      "a change of model, then a change of thinking level, with a version 3 session header "
        .. "as a third argument",
      change_of_model,
      change_of_thinking_level,
      header
    )
    ---@type TranscriptFileRecords[]
    local files = {
      {
        description = "a change of model, then a text holding a change of thinking level and "
          .. "a version 3 session header with a line feed between them",
        first = change_of_model,
        second = change_of_thinking_level .. "\n" .. header,
      },
      {
        description = "a text holding a change of model, a change of thinking level and a "
          .. "version 3 session header with line feeds between them, with no second text",
        first = table.concat({ change_of_model, change_of_thinking_level, header }, "\n"),
      },
    }
    assert_not_a_session_transcript(files)
  end
)

test(
  "a version 4 session header in the first record is a session transcript of an unsupported "
    .. "version, carrying the number 4, whatever else the header holds",
  function()
    local field = records.session_header_fields(4)
    local change_of_model = records.model_change()
    local answer = transcript_format.recognise(records.session_header(4), change_of_model)
    assert_eq(answer.kind, "unsupported_version", "a version 4 session header")
    assert_eq(answer.version, 4, "the number a version 4 session header carries")
    _H.assert_deep_eq(
      answer,
      transcript_format.recognise(records.object({ field.type, field.version }), change_of_model),
      "a version 4 session header holding nothing but its type and its version"
    )
  end
)

test(
  "a version 4 session header in the second record is a session transcript of an unsupported "
    .. "version, behind a title record or an object of another type, carrying the number 4",
  function()
    local header = records.session_header(4)
    local change_of_model = records.model_change()
    local answer_as_the_first_record = transcript_format.recognise(header, change_of_model)
    ---@type { description: string, text: string }[]
    local first_records = {
      { description = "a title record", text = records.title_record("") },
      { description = "a change of model", text = change_of_model },
    }
    for _, first_record in ipairs(first_records) do
      local description = first_record.description .. ", then a version 4 session header"
      local answer = transcript_format.recognise(first_record.text, header)
      assert_eq(answer.kind, "unsupported_version", description)
      assert_eq(answer.version, 4, description .. ": the number the answer carries")
      _H.assert_deep_eq(answer, answer_as_the_first_record, description)
    end
  end
)

test(
  "a session header of any number other than 3 is a session transcript of an unsupported "
    .. "version carrying that number, and one written 1e400 or NaN raises nothing",
  function()
    local change_of_model = records.model_change()
    for _, version in ipairs({ 2, 1, 0, -3, 30, 3.5, 2.999999, 3.000001 }) do
      local description = "a version " .. tostring(version) .. " session header"
      assert_answered(
        { kind = "unsupported_version", version = version },
        description,
        records.session_header(version),
        change_of_model
      )
    end
    ---@type table<string, TranscriptFormatAnswer>
    local answers = {}
    for _, version_text in ipairs({ "1e400", "NaN" }) do
      local description = "a session header whose version is written " .. version_text
      local is_answered, answer = pcall(
        transcript_format.recognise,
        records.session_header_with_version_written(version_text),
        change_of_model
      )
      _H.assert_true(is_answered, description .. ": raised " .. tostring(answer))
      assert_eq(answer.kind, "unsupported_version", description)
      answers[version_text] = answer
    end
    -- A NaN is not equal to itself, so only infinity is compared with the number carried.
    assert_eq(
      answers["1e400"].version,
      math.huge,
      "the number a session header whose version is written 1e400 carries"
    )
  end
)

test(
  "a session header with no version is a session transcript of an unsupported version carrying "
    .. "none, as the first record and behind a title record, whatever else the header holds",
  function()
    local field = records.session_header_fields(3)
    local change_of_model = records.model_change()
    local header = records.session_header_with_no_version()
    local answer = transcript_format.recognise(header, change_of_model)
    _H.assert_deep_eq(
      answer,
      { kind = "unsupported_version", version = "none" },
      "a session header with no version"
    )
    _H.assert_deep_eq(
      answer,
      transcript_format.recognise(records.object({ field.type }), change_of_model),
      "a session header with no version holding nothing but its type"
    )
    _H.assert_deep_eq(
      answer,
      transcript_format.recognise(records.title_record(""), header),
      "a title record, then a session header with no version"
    )
  end
)

test(
  "a session header whose version is written as text, even the text 3, is a session transcript "
    .. "of an unsupported version carrying that text as declared",
  function()
    local change_of_model = records.model_change()
    for _, version_text in ipairs({ "3", "3.0", "v3", "three", "" }) do
      local description =
        string.format("a session header whose version is the text %q", version_text)
      local header = records.session_header(version_text)
      local answer = transcript_format.recognise(header, change_of_model)
      _H.assert_deep_eq(
        answer,
        { kind = "unsupported_version", version = version_text },
        description
      )
    end
  end
)

test(
  "a session header whose version is null, true, false, a list or an object is a session "
    .. "transcript of an unsupported version carrying none, and recognising it raises nothing",
  function()
    local change_of_model = records.model_change()
    for _, version_text in ipairs({ "null", "true", "false", "[3]", '{"major":3}' }) do
      local description = "a session header whose version is written " .. version_text
      local header = records.session_header_with_version_written(version_text)
      local is_answered, answer = pcall(transcript_format.recognise, header, change_of_model)
      _H.assert_true(is_answered, description .. ": raised " .. tostring(answer))
      _H.assert_deep_eq(answer, { kind = "unsupported_version", version = "none" }, description)
    end
  end
)

test(
  "when both of the first two records are session headers the first decides, and the second is "
    .. "then just the record after it",
  function()
    local header_with_no_version = records.session_header_with_no_version()
    local version_3_header = records.session_header(3)
    local version_4_header = records.session_header(4)
    local change_of_model = records.model_change()
    ---@type { description: string, headers: [string, string], answer: TranscriptFormatAnswer }[]
    local files = {
      {
        description = "a version 4 session header, then a version 3 one",
        headers = { version_4_header, version_3_header },
        answer = { kind = "unsupported_version", version = 4 },
      },
      {
        description = "a version 3 session header, then a version 4 one",
        headers = { version_3_header, version_4_header },
        answer = { kind = "recognised" },
      },
      {
        description = "a session header with no version, then a version 3 one",
        headers = { header_with_no_version, version_3_header },
        answer = { kind = "unsupported_version", version = "none" },
      },
      {
        description = "two version 3 session headers",
        headers = { version_3_header, version_3_header },
        answer = { kind = "recognised" },
      },
    }
    for _, file in ipairs(files) do
      local first_header, second_header = file.headers[1], file.headers[2]
      _H.assert_deep_eq(
        transcript_format.recognise(first_header, second_header),
        file.answer,
        file.description
      )
      _H.assert_deep_eq(
        transcript_format.recognise(first_header, change_of_model),
        file.answer,
        file.description .. ": the first header, then a change of model"
      )
    end
  end
)

test(
  "a session header is judged by its value, not by how it is spelled: whitespace, escapes and "
    .. "other spellings of its version give the answer of the harness's own spelling",
  function()
    local harness_spelling = records.session_header(3)
    local field = records.session_header_fields(3)
    ---@type string[]
    local spaced_members = {}
    for _, member in ipairs({ field.type, field.version, field.id, field.timestamp, field.cwd }) do
      spaced_members[#spaced_members + 1] =
        string.format("%s \t:\t %s", vim.json.encode(member[1]), vim.json.encode(member[2]))
    end
    ---@type { description: string, text: string }[]
    local version_3_headers = {
      {
        description = "written with spaces and tabs around its braces, colons and commas",
        text = " \t{ \t" .. table.concat(spaced_members, " \t,\t ") .. " \t} \t",
      },
      {
        description = "whose type is written with an escape",
        text = (harness_spelling:gsub('"type":"session"', '"type":"sess\\u0069on"', 1)),
      },
      {
        description = "whose keys are written with escapes",
        text = (harness_spelling
          :gsub('^{"type":', '{"t\\u0079pe":', 1)
          :gsub('"version":', '"v\\u0065rsion":', 1)),
      },
    }
    for _, version_text in ipairs({ "3.0", "3e0", "30e-1" }) do
      version_3_headers[#version_3_headers + 1] = {
        description = "whose version is written " .. version_text,
        text = records.session_header_with_version_written(version_text),
      }
    end
    for _, header in ipairs(version_3_headers) do
      local description = "a version 3 session header " .. header.description
      _H.assert_true(header.text ~= harness_spelling, description .. ": spelled otherwise")
      _H.assert_deep_eq(
        vim.json.decode(header.text),
        vim.json.decode(harness_spelling),
        description .. ": the same value"
      )
      assert_recognised_like_the_plain_header(header.text, description)
    end
    local change_of_model = records.model_change()
    for _, version in ipairs({ { text = "4.0", number = 4 }, { text = "3.5e0", number = 3.5 } }) do
      local description = "a session header whose version is written " .. version.text
      local answer = transcript_format.recognise(
        records.session_header_with_version_written(version.text),
        change_of_model
      )
      _H.assert_deep_eq(
        answer,
        { kind = "unsupported_version", version = version.number },
        description
      )
      _H.assert_deep_eq(
        answer,
        transcript_format.recognise(records.session_header(version.number), change_of_model),
        description .. ": the answer of the harness's own spelling"
      )
    end
  end
)

test(
  "a record's text may come with its line ending still attached, and gets the answer of the "
    .. "same text without it",
  function()
    local version_3_header = records.session_header(3)
    local version_4_header = records.session_header(4)
    local title_record = records.title_record("")
    local change_of_model = records.model_change()
    local answer_behind_a_title_record = transcript_format.recognise(title_record, version_3_header)
    ---@type { description: string, text: string }[]
    local line_endings = {
      { description = "a line feed", text = "\n" },
      { description = "a carriage return and a line feed", text = "\r\n" },
      { description = "a carriage return", text = "\r" },
    }
    for _, line_ending in ipairs(line_endings) do
      local ending = line_ending.text
      local ending_in = "ending in " .. line_ending.description
      assert_recognised_like_the_plain_header(
        version_3_header .. ending,
        "a version 3 session header " .. ending_in
      )
      assert_recognised_like_the_plain_header(
        " \t" .. version_3_header .. "\t " .. ending,
        "a version 3 session header with spaces and tabs before and after it, " .. ending_in
      )
      assert_recognised_without_raising(
        title_record .. ending,
        version_3_header .. ending,
        answer_behind_a_title_record,
        "a title record and a version 3 session header, both " .. ending_in
      )
      ---@type TranscriptFileRecords[]
      local version_4_files = {
        {
          description = "a version 4 session header, then a change of model, both " .. ending_in,
          first = version_4_header .. ending,
          second = change_of_model .. ending,
        },
        {
          description = "a title record and a version 4 session header, both " .. ending_in,
          first = title_record .. ending,
          second = version_4_header .. ending,
        },
      }
      for _, file in ipairs(version_4_files) do
        _H.assert_deep_eq(
          transcript_format.recognise(file.first, file.second),
          { kind = "unsupported_version", version = 4 },
          file.description
        )
      end
      local blank_record = "a text that is nothing but " .. line_ending.description
      ---@type TranscriptFileRecords[]
      local files = {}
      add_files_holding(files, blank_record, ending)
      files[#files + 1] = {
        description = "two texts that are nothing but " .. line_ending.description,
        first = ending,
        second = ending,
      }
      assert_not_a_session_transcript(files)
      assert_recognised_without_raising(
        ending,
        version_3_header .. ending,
        answer_behind_a_title_record,
        blank_record .. ", then a version 3 session header " .. ending_in
      )
    end
  end
)

test(
  "no malformed text makes recognition raise: cut, rejected, invalid UTF-8 and random texts "
    .. "each get an answer, and nothing is printed",
  function()
    local version_3_header = records.session_header(3)
    local change_of_model = records.model_change()
    for length = 1, #version_3_header - 1 do
      assert_answered_not_a_session_transcript(
        "a version 3 session header cut after byte " .. length,
        version_3_header:sub(1, length)
      )
    end
    local arrays_nested_2000_deep = string.rep("[", 2000) .. string.rep("]", 2000)
    ---@type { description: string, text: string }[]
    local rejected_headers = {
      {
        description = "a NUL byte inside a string",
        text = records.session_header_with_text_in_its_working_directory(3, "\0"),
      },
      {
        description = "a field of arrays nested 2,000 deep",
        text = version_3_header:sub(1, -2) .. ',"nested":' .. arrays_nested_2000_deep .. "}",
      },
      {
        description = "a comment between two members",
        text = (version_3_header:gsub(',"version":', ',/* a comment */"version":', 1)),
      },
      {
        description = "single quotes around its keys",
        text = (version_3_header:gsub('"(%w+)":', "'%1':")),
      },
      {
        description = "a byte order mark before its opening brace",
        text = "\239\187\191" .. version_3_header,
      },
      {
        description = "a lone surrogate escape",
        text = records.session_header_with_text_in_its_working_directory(3, "\\ud800"),
      },
    }
    for _, rejected_header in ipairs(rejected_headers) do
      local description = "a version 3 session header with " .. rejected_header.description
      _H.assert_true(rejected_header.text ~= version_3_header, description .. ": written in")
      assert_answered_not_a_session_transcript(description, rejected_header.text)
      assert_answered_not_a_session_transcript(
        description .. ", then a change of model",
        rejected_header.text,
        change_of_model
      )
    end
    ---@type { description: string, bytes: string }[]
    local invalid_utf_8 = {
      { description = "two bytes that never start a character", bytes = "\255\254" },
      { description = "an overlong encoding of NUL", bytes = "\192\128" },
      { description = "an encoded surrogate", bytes = "\237\160\128" },
      { description = "a lone continuation byte", bytes = "\128" },
      { description = "a character beyond U+10FFFF", bytes = "\244\144\128\128" },
    }
    for _, invalid in ipairs(invalid_utf_8) do
      local holding = " session header with " .. invalid.description .. " in its working directory"
      local version_3_holding =
        records.session_header_with_text_in_its_working_directory(3, invalid.bytes)
      assert_recognised_like_the_plain_header(version_3_holding, "a version 3" .. holding)
      assert_answered(
        { kind = "unsupported_version", version = 4 },
        "a version 4" .. holding,
        records.session_header_with_text_in_its_working_directory(4, invalid.bytes),
        change_of_model
      )
    end
    ---@type table<TranscriptFormatAnswerKind, table<string, true>>
    local version_types_of_the_three_answers = {
      recognised = { ["nil"] = true },
      unsupported_version = { number = true, string = true },
      not_a_session_transcript = { ["nil"] = true },
    }
    --- Checks that a text gets one of the three answers, without raising or
    --- printing anything: an answer of an unsupported version carries a
    --- number or text, the other two carry no version.
    ---@param description string
    ---@param text string
    local function assert_one_of_the_three_answers(description, text)
      local answer = answer_without_raising_or_printing(description, text)
      local version_types = version_types_of_the_three_answers[answer.kind]
      _H.assert_true(
        version_types and version_types[type(answer.version)] == true,
        description .. ": answered " .. vim.inspect(answer)
      )
    end
    local seed = 2026
    math.randomseed(seed)
    for text_number = 1, 300 do
      ---@type string[]
      local random_bytes = {}
      for byte_number = 1, math.random(0, 64) do
        random_bytes[byte_number] = string.char(math.random(0, 255))
      end
      assert_one_of_the_three_answers(
        "seed " .. seed .. ", text of random bytes " .. text_number,
        table.concat(random_bytes)
      )
    end
    for header_number = 1, 300 do
      local position = math.random(1, #version_3_header)
      assert_one_of_the_three_answers(
        string.format(
          "seed %d, version 3 session header %d with byte %d replaced",
          seed,
          header_number,
          position
        ),
        version_3_header:sub(1, position - 1)
          .. string.char(math.random(0, 255))
          .. version_3_header:sub(position + 1)
      )
    end
  end
)

test(
  "an argument that is not text is no record: nil, a number, a boolean, a table, a function or "
    .. "vim.NIL as either argument or both gets an answer, and nothing is raised or printed",
  function()
    local version_3_header = records.session_header(3)
    --- An argument that is not text, and how a failure names it.
    ---@class TranscriptArgumentThatIsNotText
    ---@field description string
    ---@field value number|boolean|table|function|vim.NIL|nil

    ---@type TranscriptArgumentThatIsNotText[]
    local arguments_that_are_not_text = {
      { description = "nil" },
      { description = "the number 3", value = 3 },
      { description = "the number 12", value = 12 },
      { description = "true", value = true },
      { description = "false", value = false },
      {
        description = "a table holding a session header's type and version 3",
        value = { type = "session", version = 3 },
      },
      {
        description = "a function returning a version 3 session header",
        value = function()
          return version_3_header
        end,
      },
      { description = "vim.NIL", value = vim.NIL },
    }
    --- Checks that the argument beside the record text, as the first
    --- argument and as the second, gets the expected answer each time,
    --- raising nothing and printing nothing.
    ---@param argument TranscriptArgumentThatIsNotText
    ---@param record_description string
    ---@param record_text string
    ---@param expected_answer TranscriptFormatAnswer
    local function assert_answered_in_either_position(
      argument,
      record_description,
      record_text,
      expected_answer
    )
      local as_the_first = argument.description .. ", then " .. record_description
      assert_answered(
        expected_answer,
        as_the_first,
        -- Invalid on purpose: an argument that is not text is no record.
        ---@diagnostic disable-next-line: param-type-mismatch
        argument.value,
        record_text
      )
      local as_the_second = record_description .. ", then " .. argument.description
      assert_answered(
        expected_answer,
        as_the_second,
        record_text,
        -- Invalid on purpose: an argument that is not text is no record.
        ---@diagnostic disable-next-line: param-type-mismatch
        argument.value
      )
    end
    for _, argument in ipairs(arguments_that_are_not_text) do
      assert_answered_in_either_position(
        argument,
        "a change of model",
        records.model_change(),
        { kind = "not_a_session_transcript" }
      )
      for _, other_argument in ipairs(arguments_that_are_not_text) do
        assert_answered_not_a_session_transcript(
          argument.description .. ", then " .. other_argument.description,
          -- Invalid on purpose: two arguments that are not text are no records.
          ---@diagnostic disable-next-line: param-type-mismatch
          argument.value,
          -- Invalid on purpose: two arguments that are not text are no records.
          ---@diagnostic disable-next-line: param-type-mismatch
          other_argument.value
        )
      end
      assert_answered_in_either_position(
        argument,
        "a version 3 session header",
        version_3_header,
        { kind = "recognised" }
      )
      assert_answered_in_either_position(
        argument,
        "a version 4 session header",
        records.session_header(4),
        { kind = "unsupported_version", version = 4 }
      )
      assert_answered_in_either_position(
        argument,
        "a session header with no version",
        records.session_header_with_no_version(),
        { kind = "unsupported_version", version = "none" }
      )
    end
  end
)

test(
  "a record of four megabytes is answered: one of another type is not a session transcript, "
    .. "and a version 3 session header of four megabytes is recognised",
  function()
    local four_megabytes = 4 * 1024 * 1024
    local long_record =
      records.object({ { "type", "message" }, { "text", string.rep("a", four_megabytes) } })
    _H.assert_true(#long_record > four_megabytes, "the record of another type is four megabytes")
    assert_answered_not_a_session_transcript(
      "a record of another type of four megabytes, alone",
      long_record
    )
    assert_answered_not_a_session_transcript(
      "a record of another type of four megabytes, then a change of model",
      long_record,
      records.model_change()
    )
    assert_answered(
      { kind = "recognised" },
      "a record of another type of four megabytes, then a version 3 session header",
      long_record,
      records.session_header(3)
    )
    local long_header =
      records.session_header_with_text_in_its_working_directory(3, string.rep("x", four_megabytes))
    _H.assert_true(#long_header > four_megabytes, "the version 3 session header is four megabytes")
    assert_recognised_like_the_plain_header(
      long_header,
      "a version 3 session header of four megabytes"
    )
  end
)

test("the supported version is one named constant, the number 3", function()
  assert_eq(transcript_format.SUPPORTED_VERSION, 3, "the supported version")
end)

test("the three answers are a closed list of names", function()
  local answer_kinds = transcript_format.ANSWER_KINDS
  _H.assert_true(vim.islist(answer_kinds), "a list: " .. vim.inspect(answer_kinds))
  ---@type string[]
  local sorted_answer_kinds = vim.list_extend({}, answer_kinds)
  table.sort(sorted_answer_kinds)
  _H.assert_deep_eq(
    sorted_answer_kinds,
    { "not_a_session_transcript", "recognised", "unsupported_version" },
    "the names of the three answers, sorted"
  )
end)

test(
  "an answer holds which of the three it is, the version when it is unsupported, and nothing "
    .. "of the header: headers that differ in every other field get equal answers",
  function()
    -- The fields a session header holds besides its type and its version, in
    -- the harness's order, with values that differ between the two headers
    -- in each field.
    ---@type [string, any][][]
    local other_fields_of_two_headers = {
      {
        { "id", "00000000-0000-4000-8000-000000000001" },
        { "timestamp", "2026-01-02T03:04:05.678Z" },
        { "cwd", "/home/someone/projects/example" },
        { "parentSession", records.parent_session_file() },
        { "forkTrigger", "example" },
        { "title", "" },
        { "titleSource", "auto" },
      },
      {
        { "id", "00000000-0000-4000-8000-000000000002" },
        { "timestamp", "2026-03-04T05:06:07.890Z" },
        { "cwd", "/home/someone/projects/another" },
        { "parentSession", "00000000-0000-4000-8000-00000000000f" },
        { "forkTrigger", "another" },
        { "title", "A short title" },
        { "titleSource", "user" },
      },
    }
    local title_records_of_the_two_files =
      { records.title_record(""), records.title_record("A short title", "user") }
    local change_of_model = records.model_change()
    local field_3 = records.session_header_fields(3)
    local field_4 = records.session_header_fields(4)
    -- Each header's first fields: its type and the version it declares, if any.
    ---@type { description: string, fields: [string, any][], answer: TranscriptFormatAnswer }[]
    local declared_versions = {
      {
        description = "a version 3 session header",
        fields = { field_3.type, field_3.version },
        answer = { kind = "recognised" },
      },
      {
        description = "a version 4 session header",
        fields = { field_4.type, field_4.version },
        answer = { kind = "unsupported_version", version = 4 },
      },
      {
        description = "a session header with no version",
        fields = { field_3.type },
        answer = { kind = "unsupported_version", version = "none" },
      },
    }
    --- Checks that an answer is the expected one field for field and holds
    --- nothing besides: no field of its own beyond the expected, and no
    --- metatable through which a field of the header could be read.
    ---@param answer TranscriptFormatAnswer
    ---@param expected_answer TranscriptFormatAnswer
    ---@param description string
    local function assert_holds_only(answer, expected_answer, description)
      _H.assert_deep_eq(answer, expected_answer, description)
      _H.assert_nil(getmetatable(answer), description .. ": a metatable on the answer")
    end
    -- Both files' answers are checked against the one expected answer, so they
    -- are equal to each other.
    for _, declared_version in ipairs(declared_versions) do
      for file_number, other_fields in ipairs(other_fields_of_two_headers) do
        ---@type [string, any][]
        local header_fields = vim.list_extend({}, declared_version.fields)
        local header = records.object(vim.list_extend(header_fields, other_fields))
        local description =
          string.format("%s of file %d", declared_version.description, file_number)
        assert_holds_only(
          transcript_format.recognise(header, change_of_model),
          declared_version.answer,
          description .. ", as the first record"
        )
        assert_holds_only(
          transcript_format.recognise(title_records_of_the_two_files[file_number], header),
          declared_version.answer,
          description .. ", behind a title record"
        )
      end
    end
    for file_number, other_fields in ipairs(other_fields_of_two_headers) do
      ---@type [string, any][]
      local record_fields = vim.list_extend({ { "type", "message" } }, other_fields)
      local description = string.format("file %d", file_number)
      assert_holds_only(
        transcript_format.recognise(records.object(record_fields), change_of_model),
        { kind = "not_a_session_transcript" },
        description .. ": a record of another type holding a session header's other fields"
      )
      assert_holds_only(
        transcript_format.recognise(title_records_of_the_two_files[file_number], change_of_model),
        { kind = "not_a_session_transcript" },
        description .. ": a title record, then a change of model"
      )
    end
  end
)

test(
  "text outside ASCII in a title record or a session header changes nothing, written as it is "
    .. "or as \\u escapes, and the builder's title record stays 256 bytes counted in bytes",
  function()
    local title = "Café naïve, 日本語の題名 🚀"
    local working_directory = "/home/someone/projects/café-日本語-🚀"
    --- The JSON text with every character outside ASCII written as a `\u`
    --- escape, and one above U+FFFF as a surrogate pair, as an encoder that
    --- writes ASCII only writes it.
    ---@param json_text string
    ---@return string
    local function written_with_escapes(json_text)
      return (
        json_text:gsub(
          "[\192-\247][\128-\191]*",
          ---@param character string
          ---@return string
          function(character)
            -- Typed by hand: the runtime annotates char2nr as returning 0|1.
            ---@type integer
            local code_point = vim.fn.char2nr(character)
            if code_point < 0x10000 then
              return string.format("\\u%04x", code_point)
            end
            local above_the_plane = code_point - 0x10000
            return string.format(
              "\\u%04x\\u%04x",
              0xD800 + math.floor(above_the_plane / 0x400),
              0xDC00 + above_the_plane % 0x400
            )
          end
        )
      )
    end
    --- A session header of the given version holding the title and the
    --- working directory, in the order of a real header that holds a title.
    ---@param version number
    ---@return string
    local function header_holding_them(version)
      local field = records.session_header_fields(version)
      return records.object({
        field.type,
        field.version,
        field.id,
        field.timestamp,
        { "cwd", working_directory },
        { "title", title },
        { "titleSource", "user" },
      })
    end
    ---@type { description: string, title_record: string, version_3: string, version_4: string }[]
    local spellings = {
      {
        description = "written as it is",
        title_record = records.title_record(title, "user"),
        version_3 = header_holding_them(3),
        version_4 = header_holding_them(4),
      },
      {
        description = "written as \\u escapes",
        title_record = records.title_record_with_title_written(
          written_with_escapes(vim.json.encode(title)),
          "user"
        ),
        version_3 = written_with_escapes(header_holding_them(3)),
        version_4 = written_with_escapes(header_holding_them(4)),
      },
    }
    for _, spelling in ipairs(spellings) do
      local holding = " holding text outside ASCII " .. spelling.description
      assert_eq(
        #spelling.title_record + 1,
        256,
        "a title record" .. holding .. ": bytes with its line feed"
      )
      assert_answered(
        { kind = "recognised" },
        "a title record" .. holding .. ", then a version 3 session header",
        spelling.title_record,
        records.session_header(3)
      )
      assert_recognised_like_the_plain_header(
        spelling.version_3,
        "a version 3 session header" .. holding
      )
      assert_answered(
        { kind = "recognised" },
        "a title record and a version 3 session header" .. holding,
        spelling.title_record,
        spelling.version_3
      )
      assert_answered(
        { kind = "unsupported_version", version = 4 },
        "a version 4 session header" .. holding .. ", then a change of model",
        spelling.version_4,
        records.model_change()
      )
      assert_answered(
        { kind = "unsupported_version", version = 4 },
        "a title record and a version 4 session header" .. holding,
        spelling.title_record,
        spelling.version_4
      )
    end
    for _, text in ipairs({
      spellings[1].title_record,
      spellings[1].version_3,
      spellings[1].version_4,
    }) do
      _H.assert_match(text, "[\128-\255]", "a text written as it is holds bytes outside ASCII")
    end
    for _, text in ipairs({
      spellings[2].title_record,
      spellings[2].version_3,
      spellings[2].version_4,
    }) do
      _H.assert_nil(
        text:find("[\128-\255]"),
        "a text written as \\u escapes holds no byte outside ASCII: " .. text
      )
      _H.assert_match(text, "\\ud83d\\ude80", "the emoji written as a surrogate pair")
    end
    _H.assert_deep_eq(
      vim.json.decode(spellings[2].version_3),
      vim.json.decode(spellings[1].version_3),
      "a version 3 session header written as \\u escapes: the same value as written as it is"
    )
  end
)

test(
  "the module makes no editor calls: loaded by path and asked every question with the editor's "
    .. "entry points guarded it touches none of them and loads no other module, with a vim "
    .. "holding only the JSON decoder it reads nothing else, and found by its name it is the "
    .. "same file, each way with the same answers",
  function()
    _H.assert_true(#questions_asked > 0, "questions asked by the cases above")
    local load_by_path = dofile
    ---@type string[]
    local touches = {}
    --- A stand-in for one of the editor's entry points: reading a field of
    --- it, writing one or calling it is kept in `touches` under its name and
    --- raises, so that a touch the module catches is still seen.
    ---@param name string
    ---@return table
    local function guard(name)
      ---@param description string
      local function touch(description)
        touches[#touches + 1] = description
        error("the module touched " .. description, 2)
      end
      return setmetatable({}, {
        ---@param _ table
        ---@param key any
        __index = function(_, key)
          touch(name .. "." .. tostring(key))
        end,
        ---@param _ table
        ---@param key any
        __newindex = function(_, key)
          touch(name .. "." .. tostring(key) .. " (written)")
        end,
        __call = function()
          touch(name .. "()")
        end,
      })
    end
    -- Each entry point is replaced through its owner seen as a table of
    -- names, never by assigning a named field, so that no field's type
    -- takes in the stand-in's and the config's own Lua gains no diagnostic
    -- (AGENTS.md, stubs of runtime functions).
    ---@type { owner: table<string, any>, owner_name: string, name: string, real: any }[]
    local entry_points = {}
    for _, name in ipairs({
      "api",
      "fn",
      "call",
      "cmd",
      "o",
      "go",
      "bo",
      "wo",
      "opt",
      "opt_local",
      "opt_global",
      "g",
      "b",
      "w",
      "t",
      "v",
      "env",
      "schedule",
      "schedule_wrap",
      "defer_fn",
      "uv",
      "loop",
      "notify",
      "notify_once",
      "print",
    }) do
      entry_points[#entry_points + 1] = {
        owner = vim --[[@as table<string, any>]],
        owner_name = "vim",
        name = name,
      }
    end
    for _, name in ipairs({ "print", "require", "dofile", "loadfile" }) do
      entry_points[#entry_points + 1] = {
        owner = _G --[[@as table<string, any>]],
        owner_name = "_G",
        name = name,
      }
    end
    ---@type table<string, any>
    local loaded_modules = package.loaded
    ---@type table<string, true>
    local loaded_before = {}
    for name in pairs(loaded_modules) do
      loaded_before[name] = true
    end
    -- Everything is put back before anything is asserted, as the helpers
    -- that assert raise and the test runner prints.
    for _, entry_point in ipairs(entry_points) do
      entry_point.real = rawget(entry_point.owner, entry_point.name)
      entry_point.owner[entry_point.name] = guard(entry_point.owner_name .. "." .. entry_point.name)
    end
    local is_answered, answers_or_error = pcall(function()
      ---@module "andrew.jsonl.transcript_format"
      local guarded_copy = load_by_path(module_path)
      return answers_from(guarded_copy.recognise)
    end)
    for _, entry_point in ipairs(entry_points) do
      entry_point.owner[entry_point.name] = entry_point.real
    end
    ---@type string[]
    local loaded_by_the_module = {}
    for name in pairs(loaded_modules) do
      if not loaded_before[name] then
        loaded_by_the_module[#loaded_by_the_module + 1] = name
      end
    end
    _H.assert_deep_eq(touches, {}, "the editor's entry points the module touched")
    _H.assert_deep_eq(loaded_by_the_module, {}, "the modules loading it loaded")
    _H.assert_true(is_answered, "with the entry points guarded: " .. tostring(answers_or_error))
    assert_first_answers(answers_or_error, "with the editor's entry points guarded")
    -- The module loaded where `vim` holds the JSON decoder and nothing else:
    -- any other part of `vim` it reads is kept in `touches`.
    ---@type table<string, any>
    local environment = {}
    for name, value in
      pairs(_G --[[@as table<string, any>]])
    do
      environment[name] = value
    end
    environment._G = environment
    local json_with_only_the_decoder = guard("vim.json")
    rawset(json_with_only_the_decoder, "decode", vim.json.decode)
    local vim_with_only_the_decoder = guard("vim")
    rawset(vim_with_only_the_decoder, "json", json_with_only_the_decoder)
    environment.vim = vim_with_only_the_decoder
    ---@module "andrew.jsonl.transcript_format"
    local copy_with_only_the_decoder = setfenv(assert(loadfile(module_path)), environment)()
    local is_answered_with_only_the_decoder, answers_with_only_the_decoder =
      pcall(answers_from, copy_with_only_the_decoder.recognise)
    _H.assert_deep_eq(touches, {}, "the parts of vim besides the JSON decoder the module read")
    _H.assert_true(
      is_answered_with_only_the_decoder,
      "with only the JSON decoder: " .. tostring(answers_with_only_the_decoder)
    )
    assert_first_answers(answers_with_only_the_decoder, "with only the JSON decoder in vim")
    -- The module found by its name under the JSONL feature's directory of
    -- this checkout: the runtime path would find that of `~/.config/nvim`
    -- first, so this checkout goes before it while the module is required,
    -- and both are put back before anything is asserted.
    local module_name = "andrew.jsonl.transcript_format"
    ---@type string
    local runtime_path = vim.o.runtimepath
    ---@type any
    local loaded_by_name = loaded_modules[module_name]
    vim.opt.runtimepath:prepend(spec_directory .. "/..")
    local is_found_by_name, module_found_by_name = pcall(require, module_name)
    vim.o.runtimepath = runtime_path
    loaded_modules[module_name] = loaded_by_name
    _H.assert_true(is_found_by_name, "found by its name: " .. tostring(module_found_by_name))
    ---@cast module_found_by_name -string
    assert_eq(
      vim.uv.fs_realpath((debug.getinfo(module_found_by_name.recognise, "S").source:gsub("^@", ""))),
      vim.uv.fs_realpath(module_path),
      "the file of the module found by its name"
    )
    assert_first_answers(
      answers_from(module_found_by_name.recognise),
      "of the module found by its name"
    )
  end
)

test(
  "recognition works in a worker thread: loaded there by path and handed the record texts as "
    .. "arguments, it hands back each answer as plain values, equal field for field to the main "
    .. "thread's",
  function()
    --- Runs in a worker thread (`vim.uv.new_work`), in a Lua state of its
    --- own that sees none of this spec's locals (`:help lua-loop-threading`),
    --- so it uses no upvalues and is handed all it needs as arguments: it
    --- loads the module by path and recognises the two record texts. Returns
    --- whether it ran in a worker thread, then the answer as its parts, as a
    --- worker thread hands back no tables (`threadargs` in
    --- `:help luv-pseudo-types`): which of the three answers it is, and the
    --- version when it carries one.
    ---@param path_of_the_module string
    ---@param first_record_text string
    ---@param second_record_text string?
    ---@return boolean is_in_a_worker_thread
    ---@return TranscriptFormatAnswerKind kind
    ---@return (number|string)? version
    local function recognise_in_a_worker_thread(
      path_of_the_module,
      first_record_text,
      second_record_text
    )
      ---@module "andrew.jsonl.transcript_format"
      local module_in_the_thread = dofile(path_of_the_module)
      local answer = module_in_the_thread.recognise(first_record_text, second_record_text)
      return vim.is_thread(), answer.kind, answer.version
    end
    -- An upvalue would be nil in the worker thread, not an error here.
    assert_eq(
      debug.getinfo(recognise_in_a_worker_thread, "u").nups,
      0,
      "the upvalues of the function run in a worker thread"
    )
    ---@type { description: string, first: string, second: string?, answer: TranscriptFormatAnswer }[]
    local files = {
      {
        description = "a version 3 session header, then a change of model",
        first = records.session_header(3),
        second = records.model_change(),
        answer = { kind = "recognised" },
      },
      {
        description = "a title record, then a version 3 session header",
        first = records.title_record(""),
        second = records.session_header(3),
        answer = { kind = "recognised" },
      },
      {
        description = "a version 4 session header, then a change of model",
        first = records.session_header(4),
        second = records.model_change(),
        answer = { kind = "unsupported_version", version = 4 },
      },
      {
        description = "a session header with no version, then a change of model",
        first = records.session_header_with_no_version(),
        second = records.model_change(),
        answer = { kind = "unsupported_version", version = "none" },
      },
      {
        description = "a session header whose version is null, then a change of model",
        first = records.session_header_with_version_written("null"),
        second = records.model_change(),
        answer = { kind = "unsupported_version", version = "none" },
      },
      {
        description = "a change of model, with no second record",
        first = records.model_change(),
        answer = { kind = "not_a_session_transcript" },
      },
    }
    -- How long the case waits for every worker thread's result.
    local result_limit_ms = 5000
    --- What each worker thread handed back, by its file's place in `files`:
    --- `n` values, none when an error escaped the thread.
    ---@type table<integer, { n: integer, [integer]: any }>
    local results = {}
    vim.v.errmsg = ""
    for file_number, file in ipairs(files) do
      local is_queued, queue_error = vim.uv
        .new_work(
          recognise_in_a_worker_thread,
          ---@param ... uv.threadargs
          function(...)
            results[file_number] = { n = select("#", ...), ... }
          end
        )
        :queue(module_path, file.first, file.second)
      _H.assert_true(is_queued, file.description .. ": queued: " .. tostring(queue_error))
    end
    vim.wait(result_limit_ms, function()
      return vim.tbl_count(results) == #files
    end, 10)
    for file_number, file in ipairs(files) do
      local result = results[file_number]
      if result == nil then
        error(
          string.format(
            "%s: no result from the worker thread within %d ms",
            file.description,
            result_limit_ms
          )
        )
      end
      ---@cast result -nil
      if result.n == 0 then
        error(
          file.description
            .. ": the worker thread handed back nothing, as when an error escapes it: "
            .. vim.v.errmsg
        )
      end
      assert_eq(result[1], true, file.description .. ": answered in a worker thread")
      local main_thread_answer = transcript_format.recognise(file.first, file.second)
      _H.assert_deep_eq(main_thread_answer, file.answer, file.description .. ": on the main thread")
      _H.assert_deep_eq(
        { kind = result[2], version = result[3] },
        main_thread_answer,
        file.description .. ": in a worker thread, as on the main thread"
      )
    end
  end
)

test(
  "the same texts always get the same answer: asked again after every other case, after a "
    .. "caller changed an answer, of a second copy of the module, and whatever buffer, window "
    .. "and working directory are current",
  function()
    _H.assert_true(#questions_asked > 0, "questions asked by the cases above")
    ---@module "andrew.jsonl.transcript_format"
    local second_copy = dofile(module_path)
    _H.assert_true(second_copy ~= module_as_loaded, "a second copy of the module")
    assert_first_answers(answers_from(module_as_loaded.recognise), "asked again")
    --- Asks the module, changes the answer it gave as a caller might, and asks
    --- it the same question once more with nothing asked in between, so that
    --- an answer kept even only until the next question is found.
    ---@param ... any
    ---@return TranscriptFormatAnswer
    local function recognise_after_changing_its_answer(...)
      local answer = module_as_loaded.recognise(...)
      answer.kind = answer.kind == "recognised" and "not_a_session_transcript" or "recognised"
      answer.version = "changed by a caller"
      rawset(answer, "header", records.session_header(3))
      return module_as_loaded.recognise(...)
    end
    assert_first_answers(
      answers_from(recognise_after_changing_its_answer),
      "asked once more after a caller changed its answer"
    )
    assert_first_answers(
      answers_from(second_copy.recognise),
      "asked of a second copy of the module"
    )
    -- The editor is changed and put back before anything is asserted, so a
    -- failing question leaves no window, buffer or working directory behind.
    local original_window = vim.api.nvim_get_current_win()
    local original_buffer = vim.api.nvim_get_current_buf()
    local directory = vim.fn.fnamemodify(vim.fn.tempname(), ":h")
    local jsonl_buffer = vim.api.nvim_create_buf(true, false)
    vim.api.nvim_buf_set_name(jsonl_buffer, directory .. "/transcript.jsonl")
    vim.api.nvim_buf_set_lines(
      jsonl_buffer,
      0,
      -1,
      false,
      { records.title_record(""), records.session_header(3), records.model_change() }
    )
    vim.bo[jsonl_buffer].filetype = "jsonl"
    local jsonl_window = vim.api.nvim_open_win(jsonl_buffer, true, { split = "right" })
    local previous_directory = vim.fn.chdir(directory)
    local is_answered_with_a_jsonl_buffer, answers_with_a_jsonl_buffer =
      pcall(answers_from, module_as_loaded.recognise)
    vim.api.nvim_win_close(jsonl_window, true)
    vim.api.nvim_buf_delete(jsonl_buffer, { force = true })
    local empty_buffer = vim.api.nvim_create_buf(true, false)
    vim.api.nvim_set_current_buf(empty_buffer)
    vim.fn.chdir("/")
    local is_answered_with_an_empty_buffer, answers_with_an_empty_buffer =
      pcall(answers_from, module_as_loaded.recognise)
    vim.api.nvim_set_current_buf(original_buffer)
    vim.api.nvim_buf_delete(empty_buffer, { force = true })
    vim.fn.chdir(previous_directory)
    assert_eq(vim.api.nvim_get_current_win(), original_window, "the window current before")
    assert_eq(vim.uv.cwd(), previous_directory, "the working directory before")
    _H.assert_true(
      is_answered_with_a_jsonl_buffer,
      "with a JSONL buffer current: " .. tostring(answers_with_a_jsonl_buffer)
    )
    _H.assert_true(
      is_answered_with_an_empty_buffer,
      "with an empty buffer current: " .. tostring(answers_with_an_empty_buffer)
    )
    assert_first_answers(answers_with_a_jsonl_buffer, "with a JSONL buffer current")
    assert_first_answers(answers_with_an_empty_buffer, "with an empty buffer current")
  end
)

_H.finish()
