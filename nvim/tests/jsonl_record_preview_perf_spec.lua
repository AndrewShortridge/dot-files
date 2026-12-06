-- Perf spec for the record preview of a JSONL file: what the feature costs
-- before its key is pressed, and what each step of it starts.
--
-- WHAT THIS IS GUARDING
--
-- 1. Opening a JSONL file loads the entry module of the JSONL feature
--    (`andrew.jsonl`) and no other module of this config: neither the record
--    preview nor the formatter is loaded on the main thread, no worker request
--    is queued, no autocommand on cursor moves or text changes is defined and
--    no buffer is attached to.
-- 2. A second JSONL file opened in the same session loads no further module
--    and starts none of the work point 1 lists.
-- 3. The first `<leader>jr` is what loads the record preview: before it only
--    the entry module is loaded; after it the record preview is loaded, one
--    worker request was queued and the preview shows the record formatted.
-- 4. With the preview showing a record, each sideways move on it (`l`, `h`,
--    `w`, `$` and `0`, each followed by `CursorMoved`) asks the record source
--    once which record the cursor is on, and does nothing more: it fetches no
--    record, queues no worker request, loads no formatter, defines no
--    autocommand and attaches to no buffer, and the preview's lines and its
--    change count stay as they were, also once the scheduled callbacks have
--    run. A move to another record afterwards is still followed: that record
--    is fetched once, formatted in one worker request and shown.
-- 5. With the preview showing a record, a text-change event (`TextChanged`,
--    `TextChangedI` and `TextChangedP`) sent with nothing changed, or after
--    an edit to another record made without moving the cursor, asks the
--    record source once which record the cursor is on and fetches that
--    record at most once, to compare its text with the one shown, and does
--    nothing more: it queues no worker request, loads no formatter, defines
--    no autocommand and attaches to no buffer, and the preview's lines, its
--    change count and its title stay as they were, also once the scheduled
--    callbacks have run. A record removed or added after the cursor's record
--    does the same, except that the title gives the new count, its trimmed
--    part kept. An edit that does change the record's text queues exactly
--    one worker request, and the preview shows the record as edited.
-- 6. A redraw of the preview classifies only the lines it draws: with the
--    preview showing a record of 5,000 lines, and as well one of 50,000, one
--    redraw classifies the lines on screen, each once, and so no more lines
--    than the preview's window has rows, the same count for both; with it
--    showing a record shorter than its window, one redraw classifies each of
--    the record's lines once and none twice.
-- 7. The first `<leader>jr` also loads the formatter on the main thread, by
--    its path, exactly once, and not through `require`: the loaded modules of
--    this config are still the entry module and the record preview. After
--    it, a move to another record, a preview opened on a second file, the
--    preview closed and opened again, and a redraw of both previews each load
--    it no more.
-- 8. Opening a JSONL file, and a second one in the same session, sets up
--    nothing for colouring: none of the record preview's five highlight
--    groups exists, no `ColorScheme` autocommand exists, and the formatter
--    is not loaded on the main thread, by its path or through `require`. The
--    first `<leader>jr` defines the five groups, each a link to its standard
--    group: `JsonlRecordKey` to `@property`, `JsonlRecordString` to
--    `@string`, `JsonlRecordNumber` to `@number`, `JsonlRecordLiteral` to
--    `@boolean` and `JsonlRecordTrimmed` to `DiagnosticInfo`.
-- 9. Showing a record and redrawing the preview keep nothing per line: after
--    a redraw the preview's buffer holds no extmark, in any namespace;
--    showing the record and redrawing it attach to no buffer; the only
--    autocommands on scrolling (`WinScrolled`), cursor moves or text changes
--    are the five that make the preview follow its file, local to the file's
--    buffer, none in the preview's buffer and none global; and a second
--    redraw of the same lines classifies them again, as many as the first,
--    since no spans were kept.
-- 10. Lines scrolled into view are coloured in the redraw that draws them:
--    with the preview showing a record of 5,000 lines, a jump to its last
--    line in the preview's window (`G`), one back to its first line (`gg`)
--    and a page forward (`CTRL-F`), each followed by one redraw, show the
--    keys and values then on screen in their colours; the jump and the way
--    back each classify the lines on screen, each once, as many for both and
--    no more than the window has rows, and the page forward only the lines it
--    scrolled into view.
-- 11. A window that is not a preview is skipped before any line of it is
--    looked at: with the record preview loaded and no preview open, a redraw
--    of the file's window and of an ordinary window holding a record's
--    formatted lines classifies nothing; with a preview open beside its file
--    and a third window on an ordinary buffer holding exactly the preview's
--    lines, one redraw of all three classifies the preview's lines only, each
--    once, and draws that third window with none of the preview's highlight
--    groups, while the preview's keys and strings are drawn in their colours.
-- 12. After the preview closes, redraws classify nothing: after
--    `<leader>jr` closes it, also while a window split off it still shows
--    its buffer, and after `:close` in its window once that teardown has
--    finished, a redraw of the whole screen classifies no line; the preview
--    opened again after each is coloured, and a redraw classifies its lines
--    only, each once.
-- 13. A redraw starts no other work: with the preview showing a record, ten
--    redraws of the whole screen classify the preview's lines, each once per
--    redraw, and do nothing more: they queue no worker request, ask the
--    record source neither which record the cursor is on nor for a record,
--    leave the preview's change count as it was, load no formatter, by its
--    path or through `require`, attach to no buffer and define no
--    autocommand, on any event, also once the scheduled callbacks have run.
-- 14. Folding runs no fold expression and attaches nothing: with the preview
--    opened from a window whose global 'foldmethod' is "expr" and whose
--    global fold expression is a counting function, showing a record of
--    5,000 lines, redrawing it and reading its fold levels evaluate that
--    function not once, in any buffer, while the preview's lines have the
--    fold levels their nesting implies; it attaches to no buffer, adds no
--    autocommand but the preview's own, and queues one worker request, the
--    record's.
-- 15. The decoder's message for a record that is not valid JSON is
--    classified by no redraw: with the preview showing it, for `{"a": 1,`
--    and four other such records, each with its own message, moved to from
--    a valid record, a redraw of the whole screen classifies no line while
--    the message is on screen; that valid record, opened on before them and
--    moved back to after them, has its lines classified, each once.
-- 16. A blank record is classified by no redraw: with the preview showing a
--    valid record, its lines classified, a move onto an empty record, or
--    onto one of only spaces and tabs, shows one empty line under a title
--    ending in ` · empty line`, and the first redraw of the whole screen
--    after the move classifies no line.
-- 17. Colouring returns with the next valid record: on the first call of the
--    waiting condition that finds each body in the preview, a redraw of the
--    whole screen made in that same call classifies the lines of a valid
--    record, each once, no line of the decoder's message for `{"a": 1,`
--    moved to next, or of an empty record or one of only spaces and tabs
--    in its place, and the lines of the valid record moved to after it,
--    each once. That first record edited in place into one that is not
--    valid JSON has no line classified, and edited back has its lines
--    classified again, each once.
-- 18. A closed fold is drawn as its fold line: after `zM` in the preview's
--    window on a record of 5,000 lines, whose lines between its braces are
--    then one closed fold, the redraw that draws the change classifies the
--    lines it draws and no more: the record's first line, the first line of
--    the closed fold, whose fold line stands for all 4,998 of them, and the
--    record's last line, every line of the record then being on screen.
-- 19. A closed fold's fold text is evaluated only while it is drawn: with
--    the preview showing a record of 5,000 lines and nothing closed, a
--    redraw of the whole screen evaluates the record preview's fold text
--    not at all; after `zM` in the preview's window, whose lines between
--    the braces are then one closed fold, the redraw that draws the change
--    evaluates it once.
-- 20. A record's full form is written in one write, whatever its number of
--    lines: with the preview showing a record trimmed, `<leader>jR` for a
--    record whose full form is 10 lines, and as well for one whose full form
--    is 100,000 lines, sets lines once, into the preview's buffer, replacing
--    all of them with every line of the full form, and raises the preview's
--    change count by 1 for both, so by as much for 100,000 lines as for 10;
--    it attaches to no buffer and defines no autocommand, on any event, and
--    after a redraw the preview's buffer holds no extmark, in any namespace.
-- 21. Each change of form starts exactly one formatting request: with the
--    preview showing a record trimmed, `<leader>jR` to the full form, and
--    again back to the trimmed form, each queue exactly one worker request,
--    ask the record source handed to `toggle_full` once which record the
--    cursor is on and fetch that record at most once, as a text change does,
--    and load no formatter, by its path or through `require`, define no
--    autocommand, on any event, and attach to no buffer. Ten presses made
--    without waiting queue ten requests, one each, and once all have
--    returned the preview shows the record trimmed, the form it started in.
-- 22. A second key costs nothing before a key is pressed, and `<leader>jR`
--    pressed first does what `<leader>jr` pressed first does: in a session
--    of its own, a child Neovim, opening a JSONL file maps `<leader>jr` and
--    `<leader>jR`, both local to the file's buffer, loads the entry module
--    and no other module of this config, loads no formatter by its path,
--    queues no worker request and defines no autocommand on cursor moves or
--    text changes; `<leader>jR`, the first key pressed, then loads the
--    record preview, and on the main thread the formatter by its path once,
--    queues one worker request and shows the record in full form.
-- 23. Opening the preview in full form starts exactly one formatting
--    request, as opening it trimmed does: with no preview open, `<leader>jR`
--    queues exactly one worker request, asks the record source handed to
--    `toggle_full` once which record the cursor is on and fetches that
--    record once, and once that request has returned the preview shows the
--    record in full form; no further request is queued, also once the
--    scheduled callbacks have run. `<leader>jr` opening the preview on the
--    same record has the same counts.
-- 24. A sideways move keeps a record in full form and starts nothing: with
--    the preview showing a record in full form, each of `l`, `h`, `w`, `$`
--    and `0` on it costs what point 4 says it costs on a record shown
--    trimmed, and the preview's title, ending in ` · full`, stays as it was
--    too. The record is still in full form: one `<leader>jR` then shows it
--    trimmed. With the record in full form again, a move to another record
--    after a sideways move on it is still followed, as in point 4, and shows
--    that record trimmed.
-- 25. A text change that leaves the record's text alone starts no
--    formatting in full form: with the preview showing a record in full
--    form, each text change point 5 lists (an event sent with nothing
--    changed or after an edit to another record, and a record removed or
--    added after the cursor's record) costs what point 5 says it costs on a
--    record shown trimmed, and the title keeps its ending ` · full`, also
--    when it gives the new count. An edit that does change the record's
--    text then queues exactly one worker request, and the preview shows the
--    edited record in full form.
-- 26. A redraw of a record in full form classifies only the lines it draws,
--    however long the full form is: with the preview showing in full form a
--    record whose one array has 50,000 items, 23 lines when trimmed, one
--    redraw classifies the lines on screen, each once, and so no more lines
--    than the preview's window has rows, as many as for a full form of
--    5,000 lines; after `G` in the preview's window one redraw classifies
--    only the lines then on screen and draws the last items in their
--    colour; and ten redraws of the whole screen classify those lines each
--    time, queue no worker request and leave the preview's change count as
--    it was.
--
-- Points 1 to 3, 8 and 22 hold only in a session where no key of the feature
-- has been pressed yet: a loaded module stays loaded. Their cases are the
-- first of the file, and each one asserts which modules are loaded before it
-- acts, so a case run after a key fails instead of passing. Point 22 needs a
-- session whose first key is `<leader>jR`, which this one is not once point
-- 3's case has pressed `<leader>jr`, so its case runs in a child Neovim of
-- its own (`:help lua-module-load`). Points 6, 7, 9, 10, 11, 12, 13, 15, 16,
-- 17, 18 and 26 count through the formatter that point 3's case saw the
-- record preview load, so their cases come after that one, and fail when no
-- such load was seen.
--
-- Counts only, never times. Modules are read from `package.loaded`, which
-- `require` fills (`:help lua-module-load`); autocommands from
-- `nvim_get_autocmds()`, on every event Neovim has, as `getcompletion()`
-- lists them, where a case looks for any autocommand
-- (`:help getcompletion()`). Worker requests queued, buffer attachments,
-- calls that set a buffer's lines and loads of the formatter by its path are
-- counted by wrapping, with their real signatures, the work context's `queue`
-- method and `vim.uv.queue_work()`, `nvim_buf_attach()`,
-- `nvim_buf_set_lines()`, and `dofile()` and `loadfile()`; worker requests
-- started, and how many have returned, by wrapping `vim.uv.new_work()` and
-- its after-work callback; calls on the record source by wrapping, with
-- their real signatures, the functions of the source a key hands to the
-- record preview's `toggle` or `toggle_full`. Writes into the preview's
-- buffer are read from its change count (`:help b:changedtick`). A worker
-- thread has a Lua state of its own (`:help lua-loop-threading`), so the
-- formatter the worker loads is never seen here. Point 22's case runs this
-- file again in a child Neovim, which counts through the same helpers in its
-- own Lua state, reads the keys' mappings from `maparg()`
-- (`:help mapping-dict`) and writes what it saw as one line of JSON.
-- Expected lines are written out in full, so that this spec never loads the
-- formatter itself. The title is read from the winbar as Neovim evaluates it
-- (`:help nvim_eval_statusline()`). Script mode sends no text-change event
-- after an edit (`:help TextChanged`), so cases edit the file through
-- `nvim_buf_set_lines()`, which leaves the cursor on its record, as an
-- editing command would not, and send the event themselves. Lines classified
-- on the main thread are counted by wrapping, with its real signature, the
-- `spans` field of the formatter that the wrapped `dofile()` returned when
-- the record preview loaded it: the table through which its redraw hook
-- classifies each line it draws. Highlight groups are read from `hlexists()`
-- and from `nvim_get_hl()` with `create = false`. Extmarks are read from
-- `nvim_buf_get_extmarks()` with namespace `-1`, every namespace, anonymous
-- ones too (`:help nvim_buf_get_extmarks()`). Colours are read off the
-- screen through the fixtures' `coloured_text_on_screen`
-- (`:help nvim__inspect_cell()`), for keys and strings only: the two token
-- kinds whose groups `-u NONE`'s default colourscheme draws in colours of
-- their own. Uncoloured text has no foreground colour on the screen grid
-- there, so a window whose coloured text is empty is drawn with none of the
-- preview's highlight groups. Evaluations of a fold expression are counted
-- by a function of this spec that a window's global 'foldexpr' calls by
-- name (`:help v:lua-call`), which notes the buffer and the line each
-- evaluation is for (`:help fold-expr`), and evaluations of the preview's
-- fold text by wrapping, with its real signature, the record preview's
-- `fold_text`, the field its 'foldtext' calls by name. Closed folds are
-- read from `foldclosed()` and `foldclosedend()`, asked in the preview's
-- window, for which both answer (`:help foldclosed()`).
--
-- Run with: nvim --headless -u NONE -l tests/jsonl_record_preview_perf_spec.lua

local spec_directory = (debug.getinfo(1, "S").source:gsub("^@", "")):match("^(.*)[/\\]")
---@type SpecHelper
local _H = dofile(spec_directory .. "/spec_helper.lua")
local test, assert_eq, assert_true, assert_deep_eq = _H.test, _H.assert_eq, _H.assert_true, _H.assert_deep_eq

---@type JsonlRecordPreviewFixtures
local _J = dofile(spec_directory .. "/jsonl_record_preview_fixtures.lua")

--- The events on which code runs when the cursor moves or the text changes.
---@type vim.api.keyset.events[]
local CURSOR_AND_TEXT_EVENTS = { "CursorMoved", "CursorMovedI", "TextChanged", "TextChangedI", "TextChangedP" }

--- The highlight groups whose colours the cases read off the screen: those of
--- keys and strings, for the reason the header gives.
---@type string[]
local GROUPS_READ_ON_SCREEN = { "JsonlRecordKey", "JsonlRecordString" }

--- The names of the loaded modules of this config, sorted. Neovim's own
--- modules are left out: the first `:edit` of any file loads some.
---@return string[]
local function loaded_config_modules()
  ---@type string[]
  local names = {}
  for name in pairs(package.loaded --[[@as table<string, any>]]) do
    if vim.startswith(name, "andrew.") then
      names[#names + 1] = name
    end
  end
  table.sort(names)
  return names
end

--- One line per highlight group of the record preview: its name, then
--- `missing`, `empty`, `link to` the group it links to, or its definition.
--- Whether it exists is read from `hlexists()`, since `nvim_get_hl()` gives
--- `{}` both for a group that is missing and for one that exists empty; its
--- definition is read with `create = false`, since asking for a group that
--- does not exist would otherwise create it (`:help hlexists()`,
--- `:help nvim_get_hl()`).
---@return string[]
local function highlight_groups_defined()
  ---@type string[]
  local described = {}
  for _, group in ipairs({ "JsonlRecordKey", "JsonlRecordString", "JsonlRecordNumber", "JsonlRecordLiteral", "JsonlRecordTrimmed" }) do
    local definition = vim.api.nvim_get_hl(0, { name = group, create = false })
    local state = vim.fn.hlexists(group) == 0 and "missing"
      or definition.link and ("link to " .. definition.link)
      or vim.tbl_isempty(definition) and "empty"
      or vim.inspect(definition)
    described[#described + 1] = group .. ": " .. state
  end
  return described
end

--- Asserts that none of the record preview's five highlight groups exists.
---@param when string the step, for the message
local function assert_no_highlight_group_exists(when)
  assert_deep_eq(highlight_groups_defined(), {
    "JsonlRecordKey: missing",
    "JsonlRecordString: missing",
    "JsonlRecordNumber: missing",
    "JsonlRecordLiteral: missing",
    "JsonlRecordTrimmed: missing",
  }, "highlight groups " .. when .. ":")
end

--- One call of `nvim_buf_set_lines()`: its buffer, its range and how many
--- lines it set.
---@class JsonlPerfLinesSet
---@field buffer integer
---@field start integer
---@field end_ integer
---@field line_count integer

---@class JsonlPerfWorkCounts
---@field requests integer worker requests queued
---@field attaches integer calls of nvim_buf_attach()
---@field lines_set JsonlPerfLinesSet[] calls of nvim_buf_set_lines(), in order
---@field formatter_loads integer loads of json_formatter.lua by its path on the main thread

--- The formatter as the record preview loads it on the main thread, by its
--- path: only the function its redraw hook calls.
---@class JsonlPerfMainThreadFormatter
---@field spans fun(line: string): JsonSpan[]

--- The formatter the wrapped `dofile()` of `count_work_during` returned when
--- the record preview loaded it on the main thread: nil until point 3's case
--- has pressed the first `<leader>jr`.
---@type JsonlPerfMainThreadFormatter?
local main_thread_formatter = nil

--- The methods every work context shares: its metatable's `__index`.
---@class JsonlPerfWorkContextMethods
---@field queue fun(self: uv.luv_work_ctx_t, ...: uv.threadargs): boolean?, string?, uv.error_name?

-- The method table is shared by every work context, so wrapping it through a
-- context made here, once and before anything is counted, also counts the
-- contexts the feature makes.
local WORK_CONTEXT_METHODS = getmetatable(vim.uv.new_work(function() end, function() end)).__index --[[@as JsonlPerfWorkContextMethods]]

--- Runs `action` and counts the work it starts. The wrapped functions forward
--- to the real ones and are put back afterwards, also when `action` raises.
---@param action fun()
---@return JsonlPerfWorkCounts
local function count_work_during(action)
  ---@type JsonlPerfWorkCounts
  local counts = { requests = 0, attaches = 0, lines_set = {}, formatter_loads = 0 }

  ---@param filename? string
  ---@return boolean
  local function is_formatter_path(filename)
    return filename ~= nil and vim.endswith(filename, "/json_formatter.lua")
  end

  local real_queue = WORK_CONTEXT_METHODS.queue
  local real_queue_work = vim.uv.queue_work
  local real_buf_attach = vim.api.nvim_buf_attach
  local real_buf_set_lines = vim.api.nvim_buf_set_lines
  local real_dofile = _G.dofile
  local real_loadfile = _G.loadfile

  ---@param self uv.luv_work_ctx_t
  ---@param ... uv.threadargs
  ---@return boolean? success
  ---@return string? err
  ---@return uv.error_name? err_name
  ---@diagnostic disable-next-line: duplicate-set-field
  WORK_CONTEXT_METHODS.queue = function(self, ...)
    counts.requests = counts.requests + 1
    return real_queue(self, ...)
  end
  ---@param work_ctx uv.luv_work_ctx_t
  ---@param ... uv.threadargs
  ---@return boolean? success
  ---@return string? err
  ---@return uv.error_name? err_name
  ---@diagnostic disable-next-line: duplicate-set-field
  vim.uv.queue_work = function(work_ctx, ...)
    counts.requests = counts.requests + 1
    return real_queue_work(work_ctx, ...)
  end
  ---@param buf integer
  ---@param send_buffer boolean
  ---@param opts vim.api.keyset.buf_attach?
  ---@return boolean
  ---@diagnostic disable-next-line: duplicate-set-field
  vim.api.nvim_buf_attach = function(buf, send_buffer, opts)
    counts.attaches = counts.attaches + 1
    return real_buf_attach(buf, send_buffer, opts)
  end
  ---@param buf integer
  ---@param start integer
  ---@param end_ integer
  ---@param strict_indexing boolean
  ---@param replacement string[]
  ---@diagnostic disable-next-line: duplicate-set-field
  vim.api.nvim_buf_set_lines = function(buf, start, end_, strict_indexing, replacement)
    counts.lines_set[#counts.lines_set + 1] = { buffer = buf, start = start, end_ = end_, line_count = #replacement }
    real_buf_set_lines(buf, start, end_, strict_indexing, replacement)
  end
  ---@param filename? string
  ---@return any ...
  ---@diagnostic disable-next-line: duplicate-set-field
  _G.dofile = function(filename)
    if not is_formatter_path(filename) then
      return real_dofile(filename)
    end
    counts.formatter_loads = counts.formatter_loads + 1
    main_thread_formatter = real_dofile(filename) --[[@as JsonlPerfMainThreadFormatter]]
    return main_thread_formatter
  end
  ---@param filename? string
  ---@param mode? loadmode
  ---@param env? table
  ---@return function?
  ---@return string? error_message
  ---@diagnostic disable-next-line: duplicate-set-field
  _G.loadfile = function(filename, mode, env)
    if is_formatter_path(filename) then
      counts.formatter_loads = counts.formatter_loads + 1
    end
    return real_loadfile(filename, mode, env)
  end

  local ok, err = pcall(action)

  WORK_CONTEXT_METHODS.queue = real_queue
  vim.uv.queue_work = real_queue_work
  vim.api.nvim_buf_attach = real_buf_attach
  vim.api.nvim_buf_set_lines = real_buf_set_lines
  _G.dofile = real_dofile
  _G.loadfile = real_loadfile
  if not ok then
    error(err, 0)
  end
  return counts
end

--- Runs `action` and returns, in the order they were asked for, the lines
--- classified on the main thread meanwhile: every line given to `spans` of
--- `main_thread_formatter`, wrapped with its real signature and put back
--- afterwards, also when `action` raises. Raises when no load of the
--- formatter on the main thread was seen, so that a case cannot pass on a
--- count of nothing.
---@param action fun()
---@return string[]
local function lines_classified_during(action)
  local formatter = main_thread_formatter
  if formatter == nil then
    error("no load of the formatter on the main thread was seen: point 3's case loads the record preview", 2)
  end
  ---@type string[]
  local classified = {}
  local real_spans = formatter.spans
  ---@param line string
  ---@return JsonSpan[]
  ---@diagnostic disable-next-line: duplicate-set-field
  formatter.spans = function(line)
    classified[#classified + 1] = line
    return real_spans(line)
  end

  local ok, err = pcall(action)

  formatter.spans = real_spans
  if not ok then
    error(err, 0)
  end
  return classified
end

--- The lines classified on the main thread by one `:redraw`, which draws
--- only what changed since the one before (`:help :redraw`).
---@return string[]
local function lines_classified_by_a_redraw()
  return lines_classified_during(function()
    vim.cmd.redraw()
  end)
end

--- The lines classified on the main thread by one redraw of the whole
--- screen: `!` draws every window again, whatever an earlier redraw left on
--- it, where a plain `:redraw` with nothing changed draws nothing
--- (`:help :redraw`).
---@return string[]
local function lines_classified_by_redrawing_the_whole_screen()
  return lines_classified_during(function()
    vim.cmd("redraw!")
  end)
end

--- Asserts that the work counted in `counts` started nothing: no load of the
--- formatter, no worker request, no new autocommand on cursor moves or text
--- changes, no buffer attachment.
---@param counts JsonlPerfWorkCounts
---@param autocommands_before string[]
local function assert_nothing_started(counts, autocommands_before)
  assert_eq(counts.formatter_loads, 0, "loads of the formatter by its path:")
  assert_eq(counts.requests, 0, "worker requests:")
  assert_deep_eq(_J.autocommands_on(CURSOR_AND_TEXT_EVENTS), autocommands_before, "autocommands on cursor moves or text changes:")
  assert_eq(counts.attaches, 0, "buffer attachments:")
end

--- Runs `action` and counts both the work it starts, as `count_work_during`
--- does, and the calls on the record source a key hands to the record
--- preview meanwhile, as `_J.counting_source_calls_during` does.
---@param action fun()
---@return JsonlPerfWorkCounts counts
---@return JsonlRecordSourceCalls source_calls
local function count_work_and_source_calls_during(action)
  ---@type JsonlPerfWorkCounts?
  local counts = nil
  local source_calls = _J.counting_source_calls_during(function()
    counts = count_work_during(action)
  end)
  return assert(counts), source_calls
end

--- `fetches` as it is checked on a text change: at most once, or how many
--- times when more.
---@param fetches integer
---@return string
local function fetched_at_most_once(fetches)
  return fetches <= 1 and "at most once" or (fetches .. " times")
end

--- The records of a JSONL file whose second record is one object of
--- `member_count` members, keys `"k00001"` on, the value of member `number`
--- written by `value_format` from `number`, and the preview's lines for that
--- record. The formatter never trims an object, so each member is a line of
--- its own between `{` and `}`.
---@param member_count integer
---@param value_format string `%d`, or `"v%05d"`: the value as written both in the record and in the preview
---@return string[] records
---@return string[] expected the preview's lines for the second record
local function records_with_numbered_members(member_count, value_format)
  ---@type string[]
  local members = {}
  ---@type string[]
  local expected = { "{" }
  for number = 1, member_count do
    members[number] = ('"k%05d":' .. value_format):format(number, number)
    expected[number + 1] = ('  "k%05d": ' .. value_format):format(number, number) .. (number < member_count and "," or "")
  end
  expected[member_count + 2] = "}"
  return { '{"id":1}', "{" .. table.concat(members, ",") .. "}" }, expected
end

--- The preview's lines for a JSON array of the numbers 1 to `shown_count`,
--- each on a line of its own, then `marker`, when given, a trim marker: every
--- line between the brackets but the last followed by a comma. Each item is
--- its number written by `item_format`, `%d` when not given.
---@param shown_count integer
---@param marker? string
---@param item_format? string `%d`, or `"v%05d"`: the item as written both in the record and in the preview
---@return string[]
local function lines_of_an_array_of_numbers(shown_count, marker, item_format)
  ---@type string[]
  local lines = { "[" }
  for number = 1, shown_count do
    lines[number + 1] = ("  " .. (item_format or "%d")):format(number) .. ((number < shown_count or marker) and "," or "")
  end
  if marker then
    lines[#lines + 1] = "  " .. marker
  end
  lines[#lines + 1] = "]"
  return lines
end

--- The preview's lines for `_J.json_array_of_numbers(25)` in its two forms:
--- trimmed, the first 20 numbers, then a trim marker; full, every number.
--- The two differ, so that waiting for one form waits for the write that
--- brings it.
---@return string[] trimmed
---@return string[] full
local function forms_of_an_array_of_25_numbers()
  return lines_of_an_array_of_numbers(20, "… 5 more items"), lines_of_an_array_of_numbers(25)
end

--- Opens the JSONL file of `records_with_numbered_members` and shows its
--- second record in the preview. Returns the preview's window and its lines.
---@param member_count integer
---@param value_format string `%d`, or `"v%05d"`: the value as written both in the record and in the preview
---@return integer preview_window
---@return string[] expected the preview's lines
local function preview_record_of_numbered_members(member_count, value_format)
  local records, expected = records_with_numbered_members(member_count, value_format)
  _J.open_jsonl_file(records, 2)
  local preview_window = _J.open_preview()
  _J.wait_for_preview_lines(preview_window, expected)
  return preview_window, expected
end

--- Types `zM` in the preview's window and comes back to the file's, then
--- asserts that the lines between the braces of the record of
--- `preview_record_of_numbered_members` are its one closed fold.
---@param preview_window integer
---@param line_count integer the preview's lines
local function close_every_fold_of_the_record(preview_window, line_count)
  _J.type_keys("<C-w>lzM<C-w>h")
  ---@type integer[]
  local closed_folds = vim.api.nvim_win_call(preview_window, function()
    return { vim.fn.foldclosed(1), vim.fn.foldclosed(2), vim.fn.foldclosedend(2), vim.fn.foldclosed(line_count) }
  end)
  assert_deep_eq(
    closed_folds,
    { -1, 2, line_count - 1, -1 },
    "after zM, foldclosed() of the first line, foldclosed() and foldclosedend() of the second, foldclosed() of the last:"
  )
end

--- Asserts that `window` shows one of `lines` per row, and that `classified`
--- are its lines on screen from line `first_drawn` on, in order, each once,
--- and so no more than the window has rows.
---@param window integer
---@param lines string[] every line the preview shows
---@param classified string[] the lines a redraw classified
---@param first_drawn integer the first line on screen that the redraw drew
---@param moment string when, for the failure message
local function assert_classified_lines_on_screen(window, lines, classified, first_drawn, moment)
  -- Rows that lines are drawn in, the winbar's left out (`:help winheight()`).
  local rows = vim.fn.winheight(window)
  local first_on_screen, last_on_screen = vim.fn.line("w0", window), vim.fn.line("w$", window)
  assert_eq(last_on_screen - first_on_screen + 1, rows, moment .. " lines on screen, one per row:")
  assert_true(#classified <= rows, moment .. " " .. #classified .. " lines classified, in a window of " .. rows .. " rows")
  assert_deep_eq(classified, vim.list_slice(lines, first_drawn, last_on_screen), moment .. " lines classified:")
end

--- Opens a window below `file_window` on an ordinary buffer holding `lines`,
--- without focus, and returns it.
---@param file_window integer
---@param lines string[]
---@return integer
local function open_an_ordinary_window_holding(file_window, lines)
  local window = _J.open_another_window_below(file_window)
  vim.api.nvim_buf_set_lines(vim.api.nvim_win_get_buf(window), 0, -1, true, lines)
  return window
end

--- Asserts that `window` shows lines 1 to `line_count` on screen, so that a
--- redraw had each one to classify or colour, and nothing classified or
--- coloured in it is a window skipped, not one drawn short.
---@param window integer
---@param line_count integer
---@param what string the window and when, for the failure message
local function assert_every_line_on_screen(window, line_count, what)
  assert_deep_eq({ vim.fn.line("w0", window), vim.fn.line("w$", window) }, { 1, line_count }, what .. ", first and last line on screen:")
end

--- Redraws the whole screen and asserts that it classified no line, with
--- `window` showing lines 1 to `line_count` on screen after it, so that the
--- count of nothing is of a redraw that drew them.
---@param window integer
---@param line_count integer
---@param what string the window and when, for the failure message
local function assert_redrawing_the_whole_screen_classifies_nothing(window, line_count, what)
  local classified = lines_classified_by_redrawing_the_whole_screen()
  assert_every_line_on_screen(window, line_count, what)
  assert_deep_eq(classified, {}, what .. ", lines classified:")
end

--- Redraws the whole screen ten times, then runs the scheduled callbacks,
--- counting the work started meanwhile. Asserts that each redraw classified
--- `on_screen`, the lines of the preview in `preview_window` on screen, in
--- order, so that the counts of nothing are of redraws that drew them, not
--- of redraws that drew nothing; that no worker request was queued; and
--- that the preview's change count stayed as it was. Returns the counts,
--- for what a case asserts beyond that.
---@param preview_window integer
---@param on_screen string[]
---@return JsonlPerfWorkCounts
local function assert_ten_redraws_classify_and_queue_nothing(preview_window, on_screen)
  local preview_buffer = vim.api.nvim_win_get_buf(preview_window)
  local change_count_before = vim.api.nvim_buf_get_changedtick(preview_buffer)
  local redraw_count = 10
  ---@type string[]
  local classified = {}
  local counts = count_work_during(function()
    for _ = 1, redraw_count do
      vim.list_extend(classified, lines_classified_by_redrawing_the_whole_screen())
    end
    -- Runs what a redraw deferred with `vim.schedule` before the count ends.
    _J.run_scheduled_callbacks()
  end)

  ---@type string[]
  local expected_classified = {}
  for _ = 1, redraw_count do
    vim.list_extend(expected_classified, on_screen)
  end
  assert_deep_eq(classified, expected_classified, "lines classified by the ten redraws:")
  assert_eq(counts.requests, 0, "worker requests:")
  assert_eq(vim.api.nvim_buf_get_changedtick(preview_buffer), change_count_before, "preview change count:")
  return counts
end

--- Waits for `preview_window` to show `lines` and returns the lines that a
--- redraw of the whole screen classifies, made in the call of the waiting
--- condition that first finds them (`:help vim.wait()`), so the first
--- redraw after they are written; asserts that every one of them is on
--- screen.
---@param preview_window integer
---@param lines string[]
---@param what string the body and when, for the failure message
---@return string[] classified
local function classified_in_the_first_redraw_of(preview_window, lines, what)
  ---@type string[]?
  local classified = nil
  _J.wait_for_preview_lines(preview_window, lines, function()
    classified = lines_classified_by_redrawing_the_whole_screen()
  end)
  assert_every_line_on_screen(preview_window, #lines, what)
  return assert(classified)
end

--- Opens the JSONL file holding `records` as `_J.open_jsonl_file` does, then
--- runs the scheduled callbacks, among them the forget of the previous
--- case's preview, which opening the file closed by hand. Returns the file's
--- window.
---@param records string[]
---@param cursor_record integer
---@return integer file_window
local function open_jsonl_file_with_the_previous_preview_forgotten(records, cursor_record)
  local file_window = _J.open_jsonl_file(records, cursor_record)
  _J.run_scheduled_callbacks()
  return file_window
end

--- Opens the JSONL file of the records `{"id":1}`,
--- `_J.json_array_of_numbers(25)` and `third_record`, with the cursor on
--- record 2, shows that record in the preview trimmed, then in full form
--- with `<leader>jR`, runs the scheduled callbacks and asserts its full form
--- and title. Returns the file's window, the preview's and the calls on the
--- record source the preview was opened with: the one it follows the cursor
--- and the text with, whichever source a later press hands to
--- `toggle_full`.
---@param third_record string
---@return integer file_window
---@return integer preview_window
---@return JsonlRecordSourceCalls source_calls
local function open_preview_showing_record_2_in_full_form(third_record)
  local trimmed, full = forms_of_an_array_of_25_numbers()
  local file_window = open_jsonl_file_with_the_previous_preview_forgotten({ '{"id":1}', _J.json_array_of_numbers(25), third_record }, 2)
  local preview_window, source_calls = _J.open_preview_counting_source_calls()
  _J.wait_for_preview_lines(preview_window, trimmed)
  _J.press_full_record_key_and_wait_for(preview_window, full)
  _J.run_scheduled_callbacks()
  assert_deep_eq(_J.preview_lines(preview_window), full, "preview lines once record 2 is shown in full form:")
  assert_eq(_J.title_in_winbar(preview_window), "record 2 of 3 · 67 B · full", "title once record 2 is shown in full form:")
  return file_window, preview_window, source_calls
end

--- Puts the cursor on the first column of the second record in
--- `file_window`, then makes each sideways move on it, `l`, `h`, `w`, `$`
--- and `0`, each followed by `CursorMoved` and the scheduled callbacks,
--- counting the work each starts and the calls on the record source the
--- preview follows the cursor with. Asserts that each move took the cursor
--- where `expected_moves` says, with the calls and requests it lists, and
--- started nothing else, and that the preview in `preview_window` kept its
--- lines and its change count.
---@param file_window integer
---@param preview_window integer
---@param source_calls JsonlRecordSourceCalls reset before each move
---@param expected_moves string[] per move: where the cursor went, the calls on the record source and the requests queued
local function assert_each_sideways_move_on_the_second_record_starts_nothing(file_window, preview_window, source_calls, expected_moves)
  local preview_buffer = vim.api.nvim_win_get_buf(preview_window)
  local lines_before = vim.api.nvim_buf_get_lines(preview_buffer, 0, -1, false)
  -- Writing the same lines again still counts as a change, which the lines
  -- alone would not show.
  local change_count_before = vim.api.nvim_buf_get_changedtick(preview_buffer)
  local autocommands_before = _J.autocommands_on(CURSOR_AND_TEXT_EVENTS)
  vim.api.nvim_win_set_cursor(file_window, { 2, 0 })
  ---@type string[]
  local seen = {}
  ---@type JsonlPerfWorkCounts[]
  local counts_of_moves = {}
  for _, keys in ipairs({ "l", "h", "w", "$", "0" }) do
    source_calls.asks, source_calls.fetches = 0, 0
    counts_of_moves[#counts_of_moves + 1] = count_work_during(function()
      _J.move_in_the_file(keys)
      -- Runs what was deferred with `vim.schedule` before the count ends.
      _J.run_scheduled_callbacks()
    end)
    seen[#seen + 1] = ("%s: cursor %s, asked %d, fetched %d, queued %d"):format(
      keys,
      table.concat(vim.api.nvim_win_get_cursor(file_window), ","),
      source_calls.asks,
      source_calls.fetches,
      counts_of_moves[#counts_of_moves].requests
    )
  end

  assert_deep_eq(seen, expected_moves, "each sideways move:")
  for _, counts in ipairs(counts_of_moves) do
    assert_nothing_started(counts, autocommands_before)
  end
  assert_deep_eq(vim.api.nvim_buf_get_lines(preview_buffer, 0, -1, false), lines_before, "preview lines after the moves:")
  assert_eq(vim.api.nvim_buf_get_changedtick(preview_buffer), change_count_before, "preview change count after the moves:")
end

---@class JsonlPerfTextChange
---@field event vim.api.keyset.events
---@field edit? fun() an edit to the file made before the event
---@field label? string for the failure message; the event when not given

--- Makes each of `changes`, its edit first, then its event and the scheduled
--- callbacks, counting the work each starts and the calls on the record
--- source. Asserts that each asked, fetched and queued what `expected` says,
--- with the preview's change count and title as it says, that each started
--- nothing else, and that the preview in `preview_window` kept its lines.
---@param preview_window integer
---@param source_calls JsonlRecordSourceCalls reset before each change
---@param changes JsonlPerfTextChange[]
---@param expected string[] per change: the calls on the record source, the requests queued, the change count and the title
local function assert_each_text_change_starts_nothing(preview_window, source_calls, changes, expected)
  local preview_buffer = vim.api.nvim_win_get_buf(preview_window)
  local lines_before = vim.api.nvim_buf_get_lines(preview_buffer, 0, -1, false)
  local change_count_before = vim.api.nvim_buf_get_changedtick(preview_buffer)
  local autocommands_before = _J.autocommands_on(CURSOR_AND_TEXT_EVENTS)
  ---@type string[]
  local seen = {}
  ---@type JsonlPerfWorkCounts[]
  local counts_of_changes = {}
  for _, change in ipairs(changes) do
    source_calls.asks, source_calls.fetches = 0, 0
    counts_of_changes[#counts_of_changes + 1] = count_work_during(function()
      if change.edit then
        change.edit()
      end
      vim.api.nvim_exec_autocmds(change.event, {})
      _J.run_scheduled_callbacks()
    end)
    seen[#seen + 1] = ("%s: asked %d, fetched %s, queued %d, change count %s, title %s"):format(
      change.label or change.event,
      source_calls.asks,
      fetched_at_most_once(source_calls.fetches),
      counts_of_changes[#counts_of_changes].requests,
      vim.api.nvim_buf_get_changedtick(preview_buffer) == change_count_before and "kept" or "raised",
      _J.title_in_winbar(preview_window)
    )
  end

  assert_deep_eq(seen, expected, "each text-change event:")
  for _, counts in ipairs(counts_of_changes) do
    assert_nothing_started(counts, autocommands_before)
  end
  assert_deep_eq(vim.api.nvim_buf_get_lines(preview_buffer, 0, -1, false), lines_before, "preview lines after the events:")
end

--- Removes the third record of the file in `file_buffer`, then adds two
--- after the second, each followed by `TextChanged` and the scheduled
--- callbacks. Asserts that the title of the preview in `preview_window` is
--- then each of `expected_titles`, that nothing was started and that the
--- preview kept its lines and its change count.
---@param file_buffer integer
---@param preview_window integer
---@param expected_titles string[] after the record removed, then after the two added
local function assert_a_record_removed_then_two_added_keep_the_lines(file_buffer, preview_window, expected_titles)
  local preview_buffer = vim.api.nvim_win_get_buf(preview_window)
  local lines_before = vim.api.nvim_buf_get_lines(preview_buffer, 0, -1, false)
  local change_count_before = vim.api.nvim_buf_get_changedtick(preview_buffer)
  local autocommands_before = _J.autocommands_on(CURSOR_AND_TEXT_EVENTS)
  ---@type string[]
  local titles = {}

  local counts = count_work_during(function()
    vim.api.nvim_buf_set_lines(file_buffer, 2, 3, true, {})
    vim.api.nvim_exec_autocmds("TextChanged", {})
    _J.run_scheduled_callbacks()
    titles[#titles + 1] = _J.title_in_winbar(preview_window)
    vim.api.nvim_buf_set_lines(file_buffer, 2, 2, true, { '{"id":3}', '{"id":4}' })
    vim.api.nvim_exec_autocmds("TextChanged", {})
    _J.run_scheduled_callbacks()
    titles[#titles + 1] = _J.title_in_winbar(preview_window)
  end)

  assert_deep_eq(titles, expected_titles, "title after the record removed, then after the two added:")
  assert_nothing_started(counts, autocommands_before)
  assert_deep_eq(vim.api.nvim_buf_get_lines(preview_buffer, 0, -1, false), lines_before, "preview lines after the record removed and the two added:")
  assert_eq(vim.api.nvim_buf_get_changedtick(preview_buffer), change_count_before, "preview change count after the record removed and the two added:")
end

--- Moves the cursor in the file to record 3, the next record, and asserts
--- that the move is followed: the preview in `preview_window` shows
--- `expected`, and until the scheduled callbacks have run the move fetched
--- that record once and queued one worker request.
---@param preview_window integer
---@param source_calls JsonlRecordSourceCalls reset before the move
---@param expected string[] the third record's lines
local function assert_the_move_to_record_3_is_followed(preview_window, source_calls, expected)
  source_calls.asks, source_calls.fetches = 0, 0
  local counts = count_work_during(function()
    _J.move_in_the_file("j")
    _J.wait_for_preview_lines(preview_window, expected, nil, "on the move to record 3,")
    _J.run_scheduled_callbacks()
  end)
  assert_eq(source_calls.fetches, 1, "records fetched on the move to record 3:")
  assert_eq(counts.requests, 1, "worker requests on the move to record 3:")
end

--- What point 22's child Neovim saw, written as one line of JSON.
---@class JsonlPerfFirstKeyChildSaw
---@field modules_before_opening string[]
---@field autocommands_before_opening string[]
---@field after_opening { filetype: string, mappings: string[], modules: string[], formatter_loads: integer, queued: integer, started: integer, autocommands: string[] }
---@field after_the_key { modules: string[], formatter_loads: integer, queued: integer, started: integer, lines: string[], errmsg: string }

-- Point 22's case runs this file again in a child Neovim with
-- `JSONL_PERF_SPEC_FIRST_KEY_CHILD` set, so that the child counts through
-- the helpers above. It runs no case: it writes what it saw to its output
-- as one line of JSON, the last (`-l` sets 'verbose' to 1, so a message
-- would go there too), and ends the script, which ends Neovim, with code 1
-- on a Lua error (`:help -l`).
if os.getenv("JSONL_PERF_SPEC_FIRST_KEY_CHILD") then
  local requests = _J.count_worker_requests()
  local modules_before_opening = loaded_config_modules()
  local autocommands_before_opening = _J.autocommands_on(CURSOR_AND_TEXT_EVENTS)
  local opening = count_work_during(function()
    _J.open_jsonl_file({ '{"id":1}', _J.json_array_of_numbers(25) }, 2)
  end)
  ---@type string[]
  local mappings = {}
  for _, key in ipairs({ "<leader>jr", "<leader>jR" }) do
    local mapping = vim.fn.maparg(key, "n", false, true)
    mappings[#mappings + 1] = key
      .. ": "
      .. (vim.tbl_isempty(mapping) and "not mapped" or mapping.buffer == 1 and "local to the buffer" or "global")
  end
  local after_opening = {
    filetype = vim.bo.filetype,
    mappings = mappings,
    modules = loaded_config_modules(),
    formatter_loads = opening.formatter_loads,
    queued = opening.requests,
    started = requests.started,
    autocommands = _J.autocommands_on(CURSOR_AND_TEXT_EVENTS),
  }
  local preview_window = -1
  local pressing = count_work_during(function()
    preview_window = _J.open_preview_in_full_form()
    _J.wait_for_every_request_to_return(requests)
  end)
  ---@type JsonlPerfFirstKeyChildSaw
  local seen = {
    modules_before_opening = modules_before_opening,
    autocommands_before_opening = autocommands_before_opening,
    after_opening = after_opening,
    after_the_key = {
      modules = loaded_config_modules(),
      formatter_loads = pressing.formatter_loads,
      queued = pressing.requests,
      started = requests.started,
      lines = _J.preview_lines(preview_window),
      errmsg = vim.v.errmsg,
    },
  }
  io.stdout:write(vim.json.encode(seen) .. "\n")
  return
end

test("opening a JSONL file loads the entry module only: no record preview, no formatter, no worker request, nothing on cursor moves or text changes", function()
  assert_deep_eq(loaded_config_modules(), {}, "modules before opening the file:")
  local autocommands_before = _J.autocommands_on(CURSOR_AND_TEXT_EVENTS)

  local counts = count_work_during(function()
    _J.open_jsonl_file({ '{"id":1}', '{"id":2}' }, 1)
  end)

  assert_eq(vim.bo.filetype, "jsonl", "filetype:")
  assert_deep_eq(loaded_config_modules(), { "andrew.jsonl" }, "modules after opening the file:")
  assert_nothing_started(counts, autocommands_before)
end)

test("a second JSONL file opened in the same session loads nothing more", function()
  _J.open_jsonl_file({ '{"id":1}', '{"id":2}' }, 1)
  local first_buffer = vim.api.nvim_get_current_buf()
  local second_path = vim.fn.tempname() .. ".jsonl"
  vim.fn.writefile({ '{"name":"other"}' }, second_path)
  local modules_before = loaded_config_modules()
  local autocommands_before = _J.autocommands_on(CURSOR_AND_TEXT_EVENTS)

  local counts = count_work_during(function()
    -- `:edit`, not `open_jsonl_file`, which would wipe the first file's buffer.
    vim.cmd.edit(vim.fn.fnameescape(second_path))
  end)

  assert_eq(vim.api.nvim_buf_is_loaded(first_buffer), true, "first file's buffer still loaded:")
  assert_eq(vim.bo.filetype, "jsonl", "filetype of the second file:")
  assert_deep_eq(modules_before, { "andrew.jsonl" }, "modules before opening the second file:")
  assert_deep_eq(loaded_config_modules(), modules_before, "modules after opening the second file:")
  assert_nothing_started(counts, autocommands_before)
end)

test("opening a JSONL file, and a second one, sets up nothing for colouring: none of the record preview's highlight groups and no ColorScheme autocommand exists, and the formatter is not loaded on the main thread, by its path or by name", function()
  assert_deep_eq(loaded_config_modules(), { "andrew.jsonl" }, "modules before opening the files:")
  local second_path = vim.fn.tempname() .. ".jsonl"
  vim.fn.writefile({ '{"name":"other"}' }, second_path)

  local first_counts = count_work_during(function()
    _J.open_jsonl_file({ '{"id":1}', '{"id":2}' }, 1)
  end)
  local first_buffer = vim.api.nvim_get_current_buf()

  assert_eq(vim.bo.filetype, "jsonl", "filetype of the first file:")
  assert_no_highlight_group_exists("after the first file")
  assert_deep_eq(_J.autocommands_on({ "ColorScheme" }), {}, "ColorScheme autocommands after the first file:")
  assert_eq(first_counts.formatter_loads, 0, "loads of the formatter by its path during the first file:")
  assert_deep_eq(loaded_config_modules(), { "andrew.jsonl" }, "modules after the first file:")

  local second_counts = count_work_during(function()
    -- `:edit`, not `open_jsonl_file`, which would wipe the first file's buffer.
    vim.cmd.edit(vim.fn.fnameescape(second_path))
  end)

  assert_eq(vim.api.nvim_buf_is_loaded(first_buffer), true, "first file's buffer still loaded:")
  assert_eq(vim.bo.filetype, "jsonl", "filetype of the second file:")
  assert_no_highlight_group_exists("after the second file")
  assert_deep_eq(_J.autocommands_on({ "ColorScheme" }), {}, "ColorScheme autocommands after the second file:")
  assert_eq(second_counts.formatter_loads, 0, "loads of the formatter by its path during the second file:")
  assert_deep_eq(loaded_config_modules(), { "andrew.jsonl" }, "modules after the second file:")
end)

test("the first <leader>jr loads the record preview, and on the main thread the formatter by its path once, queues one worker request, defines the record preview's highlight groups, and the preview shows the record formatted", function()
  _J.open_jsonl_file({ '{"id":1}', '{"name":"second"}' }, 2)
  assert_deep_eq(loaded_config_modules(), { "andrew.jsonl" }, "modules before the key:")
  assert_no_highlight_group_exists("before the key")

  local counts = count_work_during(function()
    local preview_window = _J.open_preview()
    _J.wait_for_preview_lines(preview_window, { "{", '  "name": "second"', "}" })
  end)

  assert_deep_eq(loaded_config_modules(), { "andrew.jsonl", "andrew.jsonl.record_preview" }, "modules after the key:")
  assert_eq(counts.requests, 1, "worker requests:")
  assert_eq(counts.formatter_loads, 1, "loads of the formatter by its path:")
  assert_deep_eq(highlight_groups_defined(), {
    "JsonlRecordKey: link to @property",
    "JsonlRecordString: link to @string",
    "JsonlRecordNumber: link to @number",
    "JsonlRecordLiteral: link to @boolean",
    "JsonlRecordTrimmed: link to DiagnosticInfo",
  }, "highlight groups after the key:")
end)

test("in a session whose first key is <leader>jR, a child Neovim of its own, opening a JSONL file maps both keys and loads the entry module only, starting nothing, and the first <leader>jR loads the record preview, and on the main thread the formatter by its path once, queues one worker request and shows the record in full form", function()
  -- The same Neovim runs the child (`:help v:progpath`), with this Neovim's
  -- environment and the variable added to it (`:help vim.system()`).
  -- `:wait()` stops a child still running at the limit and gives it exit
  -- code 124 (`:help SystemObj:wait()`).
  local result = vim.system(
    { vim.v.progpath, "--headless", "-u", "NONE", "-l", spec_directory .. "/jsonl_record_preview_perf_spec.lua" },
    { text = true, env = { JSONL_PERF_SPEC_FIRST_KEY_CHILD = "1" } }
  ):wait(2 * _J.RESULT_LIMIT_MS)
  local output_lines = vim.split(result.stdout or "", "\n", { trimempty = true })
  local details = ("1: a Lua error; 124: still running at the limit; output %q, error output %q"):format(result.stdout or "", result.stderr or "")
  assert_eq(result.code, 0, "child's exit code (" .. details .. "):")
  ---@type JsonlPerfFirstKeyChildSaw
  local seen = vim.json.decode(output_lines[#output_lines])

  assert_deep_eq(seen.modules_before_opening, {}, "modules before opening the file:")
  assert_deep_eq(seen.after_opening, {
    filetype = "jsonl",
    mappings = { "<leader>jr: local to the buffer", "<leader>jR: local to the buffer" },
    modules = { "andrew.jsonl" },
    formatter_loads = 0,
    queued = 0,
    started = 0,
    autocommands = seen.autocommands_before_opening,
  }, "after opening the file:")
  -- The full form: every number of the record. Its trimmed form would show
  -- the first 20, then `… 5 more items`.
  assert_deep_eq(seen.after_the_key, {
    modules = { "andrew.jsonl", "andrew.jsonl.record_preview" },
    formatter_loads = 1,
    queued = 1,
    started = 1,
    lines = lines_of_an_array_of_numbers(25),
    errmsg = "",
  }, "after the first <leader>jR:")
end)

test("with the preview showing a record, each of l, h, w, $ and 0 on it only asks which record the cursor is on: no record is fetched, no worker request is queued, the preview's buffer is not written to, and a move to another record afterwards is still followed", function()
  local file_window = _J.open_jsonl_file({ '{"id":1}', '{"id":2,"name":"second","tags":["a","b"]}', '{"id":3}' }, 2)

  local preview_window, source_calls = _J.open_preview_counting_source_calls()
  _J.wait_for_preview_lines(preview_window, { "{", '  "id": 2,', '  "name": "second",', '  "tags": [', '    "a",', '    "b"', "  ]", "}" })
  -- From column 0 each move lands on a column of its own, and `w` never
  -- starts on the last word, from which it goes on to the next record
  -- (`:help w`).
  assert_each_sideways_move_on_the_second_record_starts_nothing(file_window, preview_window, source_calls, {
    "l: cursor 2,1, asked 1, fetched 0, queued 0",
    "h: cursor 2,0, asked 1, fetched 0, queued 0",
    "w: cursor 2,2, asked 1, fetched 0, queued 0",
    "$: cursor 2,40, asked 1, fetched 0, queued 0",
    "0: cursor 2,0, asked 1, fetched 0, queued 0",
  })

  assert_the_move_to_record_3_is_followed(preview_window, source_calls, { "{", '  "id": 3', "}" })
end)

test("with the preview showing a record, a TextChanged, TextChangedI or TextChangedP event sent with nothing changed asks which record the cursor is on, fetches it at most once, to compare it, queues no worker request, and the preview's buffer and title are not written to", function()
  _J.open_jsonl_file({ '{"id":1}', '{"id":2,"name":"second"}', '{"id":3}' }, 2)
  local preview_window, source_calls = _J.open_preview_counting_source_calls()
  _J.wait_for_preview_lines(preview_window, { "{", '  "id": 2,', '  "name": "second"', "}" })
  assert_eq(_J.title_in_winbar(preview_window), "record 2 of 3 · 24 B", "title before the events:")

  assert_each_text_change_starts_nothing(preview_window, source_calls, {
    { event = "TextChanged" },
    { event = "TextChangedI" },
    { event = "TextChangedP" },
  }, {
    "TextChanged: asked 1, fetched at most once, queued 0, change count kept, title record 2 of 3 · 24 B",
    "TextChangedI: asked 1, fetched at most once, queued 0, change count kept, title record 2 of 3 · 24 B",
    "TextChangedP: asked 1, fetched at most once, queued 0, change count kept, title record 2 of 3 · 24 B",
  })
end)

test("an edit to another record, made without moving the cursor, fetches the record under the cursor at most once, queues no worker request, and the preview's buffer and title are not written to", function()
  local file_window = _J.open_jsonl_file({ '{"id":1}', '{"id":2,"name":"second"}', '{"id":3}' }, 2)
  local preview_window, source_calls = _J.open_preview_counting_source_calls()
  _J.wait_for_preview_lines(preview_window, { "{", '  "id": 2,', '  "name": "second"', "}" })

  assert_each_text_change_starts_nothing(preview_window, source_calls, {
    {
      label = "an edit to record 3, then TextChanged",
      event = "TextChanged",
      edit = function()
        vim.api.nvim_buf_set_lines(0, 2, 3, true, { '{"id":33}' })
      end,
    },
  }, {
    "an edit to record 3, then TextChanged: asked 1, fetched at most once, queued 0, change count kept, title record 2 of 3 · 24 B",
  })
  assert_deep_eq(
    vim.api.nvim_buf_get_lines(0, 0, -1, true),
    { '{"id":1}', '{"id":2,"name":"second"}', '{"id":33}' },
    "the file's records after the edit:"
  )
  assert_deep_eq(vim.api.nvim_win_get_cursor(file_window), { 2, 0 }, "cursor in the file:")
end)

test("a record removed after the record under the cursor, then two added after it, leave the preview's lines as they were and queue no worker request, and the title gives the new count, its trimmed part kept", function()
  -- 5 items more than the formatter's default limit of 20: trimmed in one
  -- place, so a title rebuilt without its ending shows.
  local file_buffer = vim.api.nvim_win_get_buf(_J.open_jsonl_file({ '{"id":1}', _J.json_array_of_numbers(25), '{"id":3}' }, 2))
  local preview_window = _J.open_preview()
  _J.wait_for_preview_lines(preview_window, lines_of_an_array_of_numbers(20, "… 5 more items"))
  assert_eq(_J.title_in_winbar(preview_window), "record 2 of 3 · 67 B · trimmed in 1 place", "title before the edits:")

  assert_a_record_removed_then_two_added_keep_the_lines(file_buffer, preview_window, {
    "record 2 of 2 · 67 B · trimmed in 1 place",
    "record 2 of 4 · 67 B · trimmed in 1 place",
  })
end)

test("an edit that changes the text of the record under the cursor queues exactly one worker request, and the preview shows the record as edited", function()
  _J.open_jsonl_file({ '{"id":1}', '{"id":2,"name":"second"}', '{"id":3}' }, 2)
  local preview_window = _J.open_preview()
  _J.wait_for_preview_lines(preview_window, { "{", '  "id": 2,', '  "name": "second"', "}" })

  local counts = count_work_during(function()
    vim.api.nvim_buf_set_lines(0, 1, 2, true, { '{"id":7,"name":"second"}' })
    vim.api.nvim_exec_autocmds("TextChanged", {})
    _J.wait_for_preview_lines(preview_window, { "{", '  "id": 7,', '  "name": "second"', "}" })
    _J.run_scheduled_callbacks()
  end)

  assert_eq(counts.requests, 1, "worker requests:")
end)

test("one redraw of a preview showing a record of 5,000 lines, or of 50,000, classifies the lines on screen, each once, no more than the window has rows", function()
  ---@type integer[]
  local counts_classified = {}
  for _, line_count in ipairs({ 5000, 50000 }) do
    local preview_window, expected = preview_record_of_numbered_members(line_count - 2, "%d")

    local classified = lines_classified_by_a_redraw()

    assert_classified_lines_on_screen(preview_window, expected, classified, vim.fn.line("w0", preview_window), line_count .. " lines:")
    counts_classified[#counts_classified + 1] = #classified
  end
  assert_eq(counts_classified[2], counts_classified[1], "lines classified for 50,000 lines, as for 5,000:")
end)

test("one redraw of a preview showing a record shorter than its window classifies each of its lines once and none twice", function()
  _J.open_jsonl_file({ '{"id":1}', '{"id":2,"name":"second","tags":["a","b"]}' }, 2)
  local preview_window = _J.open_preview()
  local expected = { "{", '  "id": 2,', '  "name": "second",', '  "tags": [', '    "a",', '    "b"', "  ]", "}" }
  _J.wait_for_preview_lines(preview_window, expected)
  assert_true(vim.fn.winheight(preview_window) > #expected, "the record is shorter than the window")

  local classified = lines_classified_by_a_redraw()

  assert_deep_eq(classified, expected, "lines classified:")
end)

test("after the first <leader>jr, a move to another record, a preview on a second file, the preview closed and opened again, and a redraw load the formatter no more", function()
  local file_window = _J.open_jsonl_file({ '{"id":1}', '{"name":"second"}', '{"id":3}' }, 2)
  local preview_window = _J.open_preview()
  _J.wait_for_preview_lines(preview_window, { "{", '  "name": "second"', "}" })
  local second_path = vim.fn.tempname() .. ".jsonl"
  vim.fn.writefile({ '{"other":1}' }, second_path)
  ---@type string[]
  local seen = {}

  --- Runs `action` and notes, under `step`, how many loads of the formatter
  --- by its path it made.
  ---@param step string
  ---@param action fun()
  local function count_loads(step, action)
    seen[#seen + 1] = ("%s: %d"):format(step, count_work_during(action).formatter_loads)
  end

  count_loads("move to another record", function()
    _J.move_in_the_file("j")
    _J.wait_for_preview_lines(preview_window, { "{", '  "id": 3', "}" })
  end)
  count_loads("preview on a second file", function()
    vim.cmd("rightbelow vsplit " .. vim.fn.fnameescape(second_path))
    _J.wait_for_preview_lines(_J.open_preview(), { "{", '  "other": 1', "}" })
  end)
  count_loads("preview closed and opened again", function()
    vim.api.nvim_set_current_win(file_window)
    _J.type_keys("<leader>jr")
    _J.wait_for_preview_lines(_J.open_preview(), { "{", '  "id": 3', "}" })
  end)
  ---@type string[]
  local classified = {}
  count_loads("redraw", function()
    classified = lines_classified_by_redrawing_the_whole_screen()
  end)

  assert_deep_eq(seen, {
    "move to another record: 0",
    "preview on a second file: 0",
    "preview closed and opened again: 0",
    "redraw: 0",
  }, "loads of the formatter by its path:")
  -- Both previews were drawn by the redraw counted, so its count of 0 is not
  -- a redraw that drew nothing.
  table.sort(classified)
  assert_deep_eq(classified, { '  "id": 3', '  "other": 1', "{", "{", "}", "}" }, "lines classified by the redraw:")
  assert_deep_eq(loaded_config_modules(), { "andrew.jsonl", "andrew.jsonl.record_preview" }, "modules after the steps:")
end)

test("showing a record and redrawing the preview keep nothing per line: no extmark is left in the preview's buffer in any namespace, no buffer is attached to, no autocommand on scrolling, cursor moves or text changes is added beyond the file's own, and a second redraw of the same lines classifies them again, as many as the first", function()
  -- A record no other case shows, so that spans kept from an earlier case
  -- cannot stand in for those of this one.
  local file_window = _J.open_jsonl_file({ '{"id":1}', '{"kept":"nothing","lines":[16,17]}' }, 2)
  local file_buffer = vim.api.nvim_win_get_buf(file_window)
  local expected = { "{", '  "kept": "nothing",', '  "lines": [', "    16,", "    17", "  ]", "}" }
  local preview_window = -1
  ---@type string[]
  local classified_by_first_redraw = {}

  local counts = count_work_during(function()
    preview_window = _J.open_preview()
    _J.wait_for_preview_lines(preview_window, expected)
    classified_by_first_redraw = lines_classified_by_a_redraw()
  end)

  local preview_buffer = vim.api.nvim_win_get_buf(preview_window)
  -- The redraw drew every line of the record, so finding no extmark below
  -- means none was kept, not that nothing was drawn.
  assert_deep_eq(classified_by_first_redraw, expected, "lines classified by the first redraw:")
  assert_deep_eq(vim.api.nvim_buf_get_extmarks(preview_buffer, -1, 0, -1, {}), {}, "extmarks in the preview's buffer after the first redraw, in any namespace:")
  assert_eq(counts.attaches, 0, "buffer attachments:")
  -- Every autocommand on these events, global ones too, since a query by
  -- buffer sees only those local to it (`:help nvim_get_autocmds()`).
  -- `WinScrolled` is the scrolling event (`:help WinScrolled`).
  local augroup_name = "jsonl-record-preview-" .. file_buffer
  local in_file_buffer = "buffer " .. file_buffer
  assert_deep_eq(_J.autocommands_on(vim.list_extend({ "WinScrolled" }, CURSOR_AND_TEXT_EVENTS)), {
    ("CursorMoved %s %s Record preview: follow the cursor to another record"):format(augroup_name, in_file_buffer),
    ("CursorMovedI %s %s Record preview: follow the cursor to another record"):format(augroup_name, in_file_buffer),
    ("TextChanged %s %s Record preview: show the record under the cursor as edited"):format(augroup_name, in_file_buffer),
    ("TextChangedI %s %s Record preview: show the record under the cursor as edited"):format(augroup_name, in_file_buffer),
    ("TextChangedP %s %s Record preview: show the record under the cursor as edited"):format(augroup_name, in_file_buffer),
  }, "autocommands on scrolling, cursor moves or text changes:")

  local classified_by_second_redraw = lines_classified_by_redrawing_the_whole_screen()

  assert_deep_eq(classified_by_second_redraw, classified_by_first_redraw, "lines classified by the second redraw, as by the first:")
  assert_deep_eq(vim.api.nvim_buf_get_extmarks(preview_buffer, -1, 0, -1, {}), {}, "extmarks in the preview's buffer after the second redraw, in any namespace:")
end)

test("with the preview showing a record of 5,000 lines, a jump to its last line in the preview's window, one back to its first line and a page forward each show the keys and values then on screen coloured after one redraw, which classified the lines scrolled into view and no more lines than the window has rows", function()
  -- String values numbered as their keys are, so that the coloured text
  -- tells the top of the record from its end; strings, for the reason the
  -- header gives for reading keys and strings only.
  local member_count = 4998
  local preview_window, expected = preview_record_of_numbered_members(member_count, '"v%05d"')
  -- Draws the record from its first line, so that each step below redraws
  -- only what it scrolled.
  vim.cmd.redraw()
  local rows = vim.fn.winheight(preview_window)
  -- Where each step leaves the window's first line, and the first line it
  -- scrolls into view. A page is the window's height less two lines
  -- (`:help scrolling`): after `CTRL-F` the two lines still on screen are
  -- moved, not drawn again, and keep the colours of the redraw before.
  ---@type { keys: string, moment: string, first_on_screen: integer, first_scrolled_into_view: integer }[]
  local steps = {
    { keys = "G", moment = "after G,", first_on_screen = #expected - rows + 1, first_scrolled_into_view = #expected - rows + 1 },
    { keys = "gg", moment = "after gg,", first_on_screen = 1, first_scrolled_into_view = 1 },
    { keys = "<C-f>", moment = "after CTRL-F,", first_on_screen = rows - 1, first_scrolled_into_view = rows + 1 },
  }
  ---@type integer[]
  local counts_classified = {}
  for _, step in ipairs(steps) do
    _J.type_keys("<C-w>l" .. step.keys .. "<C-w>h")

    local classified = lines_classified_by_a_redraw()

    local coloured = _J.coloured_text_on_screen(preview_window, GROUPS_READ_ON_SCREEN)
    local first_on_screen, last_on_screen = vim.fn.line("w0", preview_window), vim.fn.line("w$", preview_window)
    ---@type string[]
    local expected_coloured = {}
    for line = math.max(first_on_screen, 2), math.min(last_on_screen, member_count + 1) do
      expected_coloured[#expected_coloured + 1] = ('line %d: "k%05d" in JsonlRecordKey'):format(line, line - 1)
      expected_coloured[#expected_coloured + 1] = ('line %d: "v%05d" in JsonlRecordString'):format(line, line - 1)
    end
    -- A step that left the window where it was would redraw nothing and
    -- pass the checks after this one.
    assert_eq(first_on_screen, step.first_on_screen, step.moment .. " first line on screen:")
    assert_deep_eq(coloured, expected_coloured, step.moment .. " coloured text:")
    assert_classified_lines_on_screen(preview_window, expected, classified, step.first_scrolled_into_view, step.moment)
    counts_classified[#counts_classified + 1] = #classified
  end
  assert_eq(counts_classified[2], counts_classified[1], "lines classified after gg, as after G:")
end)

test("with the record preview loaded and no preview open, a redraw of the file's window and of an ordinary window holding a record's formatted lines classifies nothing", function()
  local file_window = open_jsonl_file_with_the_previous_preview_forgotten({ '{"id":1}', '{"name":"second","tags":["a","b"]}' }, 2)
  local formatted = { "{", '  "name": "second",', '  "tags": [', '    "a",', '    "b"', "  ]", "}" }
  local ordinary_window = open_an_ordinary_window_holding(file_window, formatted)
  assert_deep_eq(loaded_config_modules(), { "andrew.jsonl", "andrew.jsonl.record_preview" }, "modules before the redraw:")
  assert_eq(#vim.api.nvim_list_wins(), 2, "windows, the file's and the ordinary one, no preview:")

  assert_redrawing_the_whole_screen_classifies_nothing(ordinary_window, #formatted, "the ordinary window")
end)

test("with a preview open beside its file and a third window on an ordinary buffer holding exactly the preview's lines, one redraw of all three classifies the preview's lines only, each once, and draws the third window with none of the preview's highlight groups", function()
  local file_window = _J.open_jsonl_file({ '{"id":1}', '{"name":"second","tags":["a","b"]}' }, 2)
  local preview_window = _J.open_preview()
  local expected = { "{", '  "name": "second",', '  "tags": [', '    "a",', '    "b"', "  ]", "}" }
  _J.wait_for_preview_lines(preview_window, expected)
  local ordinary_window = open_an_ordinary_window_holding(file_window, expected)

  local classified = lines_classified_by_redrawing_the_whole_screen()

  local coloured_in_preview = _J.coloured_text_on_screen(preview_window, GROUPS_READ_ON_SCREEN)
  local coloured_in_ordinary_window = _J.coloured_text_on_screen(ordinary_window, GROUPS_READ_ON_SCREEN)
  assert_every_line_on_screen(ordinary_window, #expected, "the ordinary window")
  -- The ordinary window's lines are the preview's, so classifying them too
  -- would list each line twice, and the file's records would be listed.
  assert_deep_eq(classified, expected, "lines classified:")
  assert_deep_eq(coloured_in_preview, {
    'line 2: "name" in JsonlRecordKey',
    'line 2: "second" in JsonlRecordString',
    'line 3: "tags" in JsonlRecordKey',
    'line 4: "a" in JsonlRecordString',
    'line 5: "b" in JsonlRecordString',
  }, "coloured text in the preview:")
  assert_deep_eq(coloured_in_ordinary_window, {}, "coloured text in the ordinary window:")
end)

test("after <leader>jr closes the preview, also while a window split off it still shows its buffer, and after :close in its window once that teardown has finished, a redraw classifies no line; the preview opened again after each is coloured, and a redraw classifies its lines only, each once", function()
  local file_window = open_jsonl_file_with_the_previous_preview_forgotten({ '{"id":1}', '{"name":"second","tags":["a","b"]}' }, 2)
  vim.v.errmsg = ""
  local expected = { "{", '  "name": "second",', '  "tags": [', '    "a",', '    "b"', "  ]", "}" }
  local expected_coloured = {
    'line 2: "name" in JsonlRecordKey',
    'line 2: "second" in JsonlRecordString',
    'line 3: "tags" in JsonlRecordKey',
    'line 4: "a" in JsonlRecordString',
    'line 5: "b" in JsonlRecordString',
  }

  --- Opens the preview from the file's window, waits for the record, then
  --- asserts, under `moment`, that one redraw of the whole screen classified
  --- the preview's lines only, each once, and drew its keys and strings in
  --- their colours.
  ---@param moment string
  local function assert_preview_opened_again_is_coloured(moment)
    vim.api.nvim_set_current_win(file_window)
    local preview_window = _J.open_preview()
    _J.wait_for_preview_lines(preview_window, expected)

    local classified = lines_classified_by_redrawing_the_whole_screen()

    local coloured = _J.coloured_text_on_screen(preview_window, GROUPS_READ_ON_SCREEN)
    assert_deep_eq(classified, expected, moment .. " lines classified:")
    assert_deep_eq(coloured, expected_coloured, moment .. " coloured text in the preview:")
  end

  local preview_window = _J.open_preview()
  _J.wait_for_preview_lines(preview_window, expected)
  local preview_buffer = vim.api.nvim_win_get_buf(preview_window)
  -- A window split off the preview shows its buffer, which stays once the
  -- preview's window is closed: a lookup still holding the preview would
  -- then colour it, where a wiped buffer is never drawn again.
  local split_off_window = vim.api.nvim_open_win(preview_buffer, false, { split = "below", win = preview_window })
  ---@type string[]
  local both_windows = vim.list_extend(vim.list_slice(expected), expected)
  table.sort(both_windows)
  local classified_while_open = lines_classified_by_redrawing_the_whole_screen()
  table.sort(classified_while_open)
  assert_deep_eq(classified_while_open, both_windows, "before <leader>jr, lines classified in the preview and the window split off it:")

  _J.type_keys("<leader>jr")

  assert_true(not vim.api.nvim_win_is_valid(preview_window), "after <leader>jr, the preview's window is closed")
  assert_eq(vim.api.nvim_win_get_buf(split_off_window), preview_buffer, "after <leader>jr, buffer of the window split off the preview:")
  assert_redrawing_the_whole_screen_classifies_nothing(split_off_window, #expected, "after <leader>jr, the window split off the preview")

  vim.api.nvim_win_close(split_off_window, true)
  assert_preview_opened_again_is_coloured("opened again after <leader>jr,")

  _J.type_keys("<C-w>l:close<CR>")
  assert_eq(#vim.api.nvim_list_wins(), 1, "after :close in the preview, windows, the file's only:")
  _J.run_scheduled_callbacks()
  assert_redrawing_the_whole_screen_classifies_nothing(file_window, 2, "after :close, the file's window")

  assert_preview_opened_again_is_coloured("opened again after :close,")
  assert_eq(vim.v.errmsg, "", "error message:")
end)

test("with the preview showing a record, ten redraws of the whole screen classify its lines each time and start nothing else: no worker request is queued, the record source is neither asked which record the cursor is on nor for a record, the preview's buffer is not written to, no formatter is loaded, no buffer is attached to and no autocommand is defined", function()
  open_jsonl_file_with_the_previous_preview_forgotten({ '{"id":1}', '{"id":2,"name":"second","tags":["a","b"]}', '{"id":3}' }, 2)
  local preview_window, source_calls = _J.open_preview_counting_source_calls()
  local expected = { "{", '  "id": 2,', '  "name": "second",', '  "tags": [', '    "a",', '    "b"', "  ]", "}" }
  _J.wait_for_preview_lines(preview_window, expected)
  -- On any event, so that an autocommand defined on any event is seen, not
  -- only one on cursor moves or text changes.
  local autocommands_before = _J.autocommands_on(_J.EVERY_EVENT)
  -- The open asked once and fetched once; only the redraws are counted.
  source_calls.asks, source_calls.fetches = 0, 0

  local counts = assert_ten_redraws_classify_and_queue_nothing(preview_window, expected)

  assert_every_line_on_screen(preview_window, #expected, "the preview")
  assert_eq(counts.formatter_loads, 0, "loads of the formatter by its path:")
  assert_deep_eq(loaded_config_modules(), { "andrew.jsonl", "andrew.jsonl.record_preview" }, "modules after the redraws:")
  assert_deep_eq(source_calls, { asks = 0, fetches = 0 }, "calls on the record source:")
  assert_eq(counts.attaches, 0, "buffer attachments:")
  assert_deep_eq(_J.autocommands_on(_J.EVERY_EVENT), autocommands_before, "autocommands on any event:")
end)

test("showing a record of 5,000 lines in a preview opened from a window whose global 'foldmethod' is expr evaluates the window's global fold expression, a counting function, not once, attaches to no buffer, adds no autocommand but the preview's own and queues one worker request, the record's", function()
  ---@type string[]
  local evaluations = {}
  --- The fold expression of the file's window, by its global value: notes
  --- the buffer and the line each evaluation is for (`:help fold-expr`), and
  --- gives every line fold level 0.
  ---@return integer
  _G.jsonl_record_preview_perf_spec_counted_fold_level = function()
    evaluations[#evaluations + 1] = ("buffer %d, line %d"):format(vim.api.nvim_get_current_buf(), vim.v.lnum)
    return 0
  end
  local fold_expression = "v:lua.jsonl_record_preview_perf_spec_counted_fold_level()"
  -- 'foldmethod' first, so that putting the values back evaluates nothing.
  ---@type string[]
  local option_names = { "foldmethod", "foldexpr" }
  ---@type table<string, string>
  local file_window_values = { foldmethod = "expr", foldexpr = fold_expression }
  -- The window the file is opened in: `open_jsonl_file` keeps the current
  -- window, and only that one.
  local window = vim.api.nvim_get_current_win()
  ---@type table<string, string>
  local real_values = {}
  -- Global values, set before the file is opened: the file's buffer, new to
  -- the window, takes them (`:help local-options`), and the window's folds
  -- are computed as the file is opened, not when the preview opens.
  for _, name in ipairs(option_names) do
    real_values[name] = vim.api.nvim_get_option_value(name, { win = window, scope = "global" }) --[[@as string]]
    vim.api.nvim_set_option_value(name, file_window_values[name], { win = window, scope = "global" })
  end
  local records, expected = records_with_numbered_members(4998, "%d")
  ---@type table<string, string>
  local file_window_globals = {}
  local evaluations_opening_the_file = 0
  local file_buffer, preview_window = -1, -1
  ---@type integer[]
  local fold_levels = {}
  ---@type string[]
  local autocommands_before = {}
  ---@type string[]
  local autocommands_after = {}
  ---@type JsonlPerfWorkCounts
  local counts = { requests = 0, attaches = 0, lines_set = {}, formatter_loads = 0 }

  local ran, error_raised = pcall(function()
    local file_window = open_jsonl_file_with_the_previous_preview_forgotten(records, 2)
    file_buffer = vim.api.nvim_win_get_buf(file_window)
    for _, name in ipairs(option_names) do
      file_window_globals[name] = vim.api.nvim_get_option_value(name, { win = file_window, scope = "global" }) --[[@as string]]
    end
    evaluations_opening_the_file = #evaluations
    evaluations = {}
    autocommands_before = _J.autocommands_on(_J.EVERY_EVENT)
    counts = count_work_during(function()
      preview_window = _J.open_preview()
      _J.wait_for_preview_lines(preview_window, expected)
      vim.cmd("redraw!")
      fold_levels = vim.api.nvim_win_call(preview_window, function()
        return { vim.fn.foldlevel(1), vim.fn.foldlevel(2), vim.fn.foldlevel(#expected) }
      end) --[[@as integer[] ]]
      -- Runs what opening the preview deferred with `vim.schedule` before the
      -- count ends.
      _J.run_scheduled_callbacks()
    end)
    autocommands_after = _J.autocommands_on(_J.EVERY_EVENT)
  end)

  -- Put back before anything is asserted, the window's local values too,
  -- which the file's buffer took from the global ones: no later redraw then
  -- calls the counting function once it is gone.
  for _, name in ipairs(option_names) do
    vim.api.nvim_set_option_value(name, real_values[name], { win = window })
  end
  _G.jsonl_record_preview_perf_spec_counted_fold_level = nil
  if not ran then
    error(error_raised, 0)
  end

  -- The function was the file window's fold expression and was called, so
  -- finding it evaluated not once below is a preview that evaluated no fold
  -- expression, not one that had none to evaluate.
  assert_deep_eq(file_window_globals, file_window_values, "global values of the file's window:")
  assert_true(evaluations_opening_the_file > 0, "the fold expression was evaluated " .. evaluations_opening_the_file .. " times opening the file")
  -- Folds were computed, by indentation, for the first and the last line.
  assert_deep_eq(fold_levels, { 0, 1, 0 }, "fold levels of the preview's lines 1, 2 and 5,000:")
  local preview_buffer = vim.api.nvim_win_get_buf(preview_window)
  assert_deep_eq(evaluations, {}, ("evaluations of the fold expression, in any buffer (the preview's is buffer %d):"):format(preview_buffer))
  assert_eq(counts.attaches, 0, "buffer attachments:")
  assert_eq(counts.requests, 1, "worker requests:")
  -- Autocommands added: those in the list after the preview opened and not
  -- in the one before, each as many times as it is there more often.
  ---@type table<string, integer>
  local times_before = {}
  for _, described in ipairs(autocommands_before) do
    times_before[described] = (times_before[described] or 0) + 1
  end
  ---@type string[]
  local added = {}
  for _, described in ipairs(autocommands_after) do
    if (times_before[described] or 0) > 0 then
      times_before[described] = times_before[described] - 1
    else
      added[#added + 1] = described
    end
  end
  table.sort(added)
  local augroup_name = "jsonl-record-preview-" .. file_buffer
  local in_file_buffer = "buffer " .. file_buffer
  local follow = "Record preview: follow the cursor to another record"
  local as_edited = "Record preview: show the record under the cursor as edited"
  ---@type string[]
  local preview_own = {
    ("BufEnter %s %s %s"):format(augroup_name, in_file_buffer, follow),
    ("CursorMoved %s %s %s"):format(augroup_name, in_file_buffer, follow),
    ("CursorMovedI %s %s %s"):format(augroup_name, in_file_buffer, follow),
    ("WinEnter %s %s %s"):format(augroup_name, in_file_buffer, follow),
    ("TextChanged %s %s %s"):format(augroup_name, in_file_buffer, as_edited),
    ("TextChangedI %s %s %s"):format(augroup_name, in_file_buffer, as_edited),
    ("TextChangedP %s %s %s"):format(augroup_name, in_file_buffer, as_edited),
    ("BufWinLeave %s %s Record preview: close with the file once it leaves its last window"):format(augroup_name, in_file_buffer),
    ("BufWipeout %s %s Record preview: close with the file once its buffer is wiped out"):format(augroup_name, in_file_buffer),
    ("QuitPre %s %s Record preview: close before the file's last window is quit"):format(augroup_name, in_file_buffer),
    ("BufWipeout %s buffer %d Record preview: forget it once it is closed by hand"):format(augroup_name, preview_buffer),
  }
  table.sort(preview_own)
  assert_deep_eq(added, preview_own, "autocommands added, on any event:")
end)

test('with the preview showing the decoder\'s message for a record that is not valid JSON, `{"a": 1,` and four others, each with its own message, moved to from a valid record, a redraw of the whole screen classifies no line, and that valid record, opened on before them and moved back to after them, has its lines classified, each once', function()
  ---@type { record: string, message: string }[]
  local invalid = {
    { record = '{"a": 1,', message = "Expected object key string but found T_END at character 9" },
    { record = '{"a":1} trailing', message = "Expected the end but found invalid token at character 9" },
    { record = '{"a":1}{"b":2}', message = "Expected the end but found T_OBJ_BEGIN at character 8" },
    { record = _J.json_array_of_numbers(25) .. " x", message = "Expected the end but found invalid token at character 69" },
    { record = '{"id":1', message = "Expected comma or object end but found T_END at character 8" },
  }
  ---@type string[]
  local records = { '{"id":1,"tags":["a"]}' }
  for _, shown in ipairs(invalid) do
    records[#records + 1] = shown.record
  end
  local expected = { "{", '  "id": 1,', '  "tags": [', '    "a"', "  ]", "}" }

  --- Asserts, under `moment`, that the preview shows record 1 and that the
  --- first redraw of the whole screen that draws it classifies its lines,
  --- each once.
  ---@param preview_window integer
  ---@param moment string
  local function assert_valid_record_classified(preview_window, moment)
    assert_deep_eq(classified_in_the_first_redraw_of(preview_window, expected, moment .. ", the preview"), expected, moment .. ", lines classified of record 1:")
  end

  open_jsonl_file_with_the_previous_preview_forgotten(records, 1)
  local preview_window = _J.open_preview()
  assert_valid_record_classified(preview_window, "opened on it")

  for index, shown in ipairs(invalid) do
    _J.move_in_the_file("j")
    local what = ("record %d, the preview"):format(index + 1)
    assert_deep_eq(classified_in_the_first_redraw_of(preview_window, { shown.message }, what), {}, what .. ", lines classified:")
  end
  _J.move_in_the_file("gg")

  assert_valid_record_classified(preview_window, "moved back to it")
end)

test("with the preview showing a valid record, a move onto an empty record, or onto one of only spaces and tabs, clears the mark with the lines: the first redraw of the whole screen after the move classifies no line", function()
  local expected = { "{", '  "id": 1,', '  "tags": [', '    "a"', "  ]", "}" }
  ---@type { record: string, name: string, title: string }[]
  local blank = {
    { record = "", name = "empty record 2", title = "record 2 of 2 · 0 B · empty line" },
    { record = " \t \t", name = "record 2 of spaces and tabs", title = "record 2 of 2 · 4 B · empty line" },
  }
  -- A file of its own for each blank record, so that the case never moves
  -- back to a valid record after a blank one.
  for _, shown in ipairs(blank) do
    open_jsonl_file_with_the_previous_preview_forgotten({ '{"id":1,"tags":["a"]}', shown.record }, 1)
    local preview_window = _J.open_preview()
    assert_deep_eq(classified_in_the_first_redraw_of(preview_window, expected, shown.name .. ", before the move"), expected, shown.name .. ", before the move, lines classified of record 1:")

    _J.move_in_the_file("j")
    assert_deep_eq(classified_in_the_first_redraw_of(preview_window, { "" }, shown.name .. ", the preview"), {}, shown.name .. ", the preview, lines classified:")
    assert_eq(_J.title_in_winbar(preview_window), shown.title, shown.name .. ", title:")
  end
end)

test('colouring returns with the next valid record: in the first redraw of the whole screen after each body is written, made inside the waiting condition, a valid record has its lines classified, each once, the decoder\'s message for `{"a": 1,` moved to next, or an empty record or one of only spaces and tabs in its place, no line, and the valid record moved to after it its lines, each once; that first record edited in place into one that is not valid JSON has no line classified, and edited back has its lines classified again, each once', function()
  local first_record = '{"id":1,"tags":["a"]}'
  local first_record_lines = { "{", '  "id": 1,', '  "tags": [', '    "a"', "  ]", "}" }
  local third_record_lines = { "{", '  "name": "x"', "}" }
  ---@type { record: string, lines: string[] }[]
  local middle_bodies = {
    { record = '{"a": 1,', lines = { "Expected object key string but found T_END at character 9" } },
    { record = "", lines = { "" } },
    { record = " \t \t", lines = { "" } },
  }

  for _, middle in ipairs(middle_bodies) do
    local moment = ("with %q in the middle"):format(middle.record)
    open_jsonl_file_with_the_previous_preview_forgotten({ first_record, middle.record, '{"name":"x"}' }, 1)
    local preview_window = _J.open_preview()
    assert_deep_eq(
      classified_in_the_first_redraw_of(preview_window, first_record_lines, moment .. ", record 1"),
      first_record_lines,
      moment .. ", lines classified of record 1:"
    )

    _J.move_in_the_file("j")
    assert_deep_eq(
      classified_in_the_first_redraw_of(preview_window, middle.lines, moment .. ", record 2"),
      {},
      moment .. ", lines classified of record 2:"
    )

    _J.move_in_the_file("j")
    assert_deep_eq(
      classified_in_the_first_redraw_of(preview_window, third_record_lines, moment .. ", record 3"),
      third_record_lines,
      moment .. ", lines classified of record 3:"
    )
  end

  open_jsonl_file_with_the_previous_preview_forgotten({ first_record, '{"name":"x"}' }, 1)
  local preview_window = _J.open_preview()
  assert_deep_eq(
    classified_in_the_first_redraw_of(preview_window, first_record_lines, "before the edit, record 1"),
    first_record_lines,
    "before the edit, lines classified of record 1:"
  )

  vim.api.nvim_buf_set_lines(0, 0, 1, true, { '{"id":1,"tags":["a"]' })
  vim.api.nvim_exec_autocmds("TextChanged", {})
  assert_deep_eq(
    classified_in_the_first_redraw_of(
      preview_window,
      { "Expected comma or object end but found T_END at character 21" },
      "record 1 edited into one that is not valid JSON"
    ),
    {},
    "record 1 edited into one that is not valid JSON, lines classified:"
  )

  vim.api.nvim_buf_set_lines(0, 0, 1, true, { first_record })
  vim.api.nvim_exec_autocmds("TextChanged", {})
  assert_deep_eq(
    classified_in_the_first_redraw_of(preview_window, first_record_lines, "record 1 edited back"),
    first_record_lines,
    "record 1 edited back, lines classified:"
  )
end)

test("after zM on a record of 5,000 lines, the redraw that draws the change classifies only the lines it draws: the record's first line, the first line of its one closed fold, whose fold line stands for the 4,998 lines between its braces, and its last line", function()
  local preview_window, expected = preview_record_of_numbered_members(4998, "%d")
  -- Draws the record from its first line, so that the redraw counted below
  -- draws what zM changed.
  vim.cmd.redraw()
  close_every_fold_of_the_record(preview_window, #expected)

  local classified = lines_classified_by_a_redraw()

  assert_every_line_on_screen(preview_window, #expected, "after zM, the preview")
  assert_deep_eq(classified, { expected[1], expected[2], expected[#expected] }, "after zM, lines classified:")
end)

test("with the preview showing a record of 5,000 lines and nothing closed, a redraw of the whole screen evaluates the fold text not at all, and after zM in the preview's window, whose lines between the braces are then one closed fold, the redraw that draws the change evaluates it once", function()
  local preview_window, expected = preview_record_of_numbered_members(4998, "%d")
  local record_preview = require("andrew.jsonl.record_preview")
  local evaluations = 0
  local real_fold_text = record_preview.fold_text
  ---@return string
  ---@diagnostic disable-next-line: duplicate-set-field
  record_preview.fold_text = function()
    evaluations = evaluations + 1
    return real_fold_text()
  end
  ---@type { nothing_closed: integer, after_zM: integer }
  local counted = { nothing_closed = 0, after_zM = 0 }
  local ok, err = pcall(function()
    vim.cmd("redraw!")
    counted.nothing_closed = evaluations
    close_every_fold_of_the_record(preview_window, #expected)
    evaluations = 0
    vim.cmd.redraw()
    counted.after_zM = evaluations
  end)
  record_preview.fold_text = real_fold_text
  if not ok then
    error(err, 0)
  end
  assert_deep_eq(counted, { nothing_closed = 0, after_zM = 1 }, "evaluations of the fold text, with nothing closed and after zM:")
end)

test("with the preview showing a record trimmed, <leader>jR writes the record's full form into the preview's buffer in one call of nvim_buf_set_lines, for a full form of 10 lines as for one of 100,000, raising the preview's change count by 1 for both, and attaches to no buffer, defines no autocommand and leaves no extmark in the preview's buffer", function()
  local long_string = ("x"):rep(2500)
  -- Each record's trimmed form differs from its full form, so that waiting
  -- for the full form waits for the press's write.
  ---@type { name: string, record: string, trimmed: string[], full: string[] }[]
  local shown_records = {
    {
      name = "full form of 10 lines",
      record = '["' .. long_string .. '",2,3,4,5,6,7,8]',
      trimmed = { "[", '  "' .. ("x"):rep(2000) .. '",  … 500 more characters', "  2,", "  3,", "  4,", "  5,", "  6,", "  7,", "  8", "]" },
      full = { "[", '  "' .. long_string .. '",', "  2,", "  3,", "  4,", "  5,", "  6,", "  7,", "  8", "]" },
    },
    {
      name = "full form of 100,000 lines",
      record = _J.record_slow_to_format_in_full_form_only(),
      trimmed = lines_of_an_array_of_numbers(20, "… 99,978 more items"),
      full = lines_of_an_array_of_numbers(99998),
    },
  }

  ---@type string[]
  local seen = {}
  for _, shown in ipairs(shown_records) do
    open_jsonl_file_with_the_previous_preview_forgotten({ '{"id":1}', shown.record }, 2)
    local preview_window = _J.open_preview()
    _J.wait_for_preview_lines(preview_window, shown.trimmed)
    _J.run_scheduled_callbacks()
    local preview_buffer = vim.api.nvim_win_get_buf(preview_window)
    local change_count_before = vim.api.nvim_buf_get_changedtick(preview_buffer)
    local autocommands_before = _J.autocommands_on(_J.EVERY_EVENT)
    local counts = count_work_during(function()
      _J.press_full_record_key_and_wait_for(preview_window, shown.full)
      _J.run_scheduled_callbacks()
    end)
    vim.cmd.redraw()

    ---@type string[]
    local lines_set = {}
    for _, call in ipairs(counts.lines_set) do
      lines_set[#lines_set + 1] = ("into %s, from %d to %d, %d lines"):format(
        call.buffer == preview_buffer and "the preview's buffer" or ("buffer " .. call.buffer),
        call.start,
        call.end_,
        call.line_count
      )
    end
    local change_count_raised = vim.api.nvim_buf_get_changedtick(preview_buffer) - change_count_before
    seen[#seen + 1] = ("%s: change count raised by %d, lines set %s"):format(shown.name, change_count_raised, table.concat(lines_set, "; "))
    assert_eq(counts.attaches, 0, shown.name .. ", buffers attached to:")
    assert_deep_eq(_J.autocommands_on(_J.EVERY_EVENT), autocommands_before, shown.name .. ", autocommands:")
    assert_deep_eq(vim.api.nvim_buf_get_extmarks(preview_buffer, -1, 0, -1, {}), {}, shown.name .. ", extmarks in the preview's buffer:")
  end

  assert_deep_eq(seen, {
    "full form of 10 lines: change count raised by 1, lines set into the preview's buffer, from 0 to -1, 10 lines",
    "full form of 100,000 lines: change count raised by 1, lines set into the preview's buffer, from 0 to -1, 100000 lines",
  }, "change count raised and lines set by <leader>jR:")
end)

test("with the preview showing a record trimmed, each <leader>jR, to the full form and back, queues exactly one worker request, asks the record source once which record the cursor is on, fetches that record at most once, loads no formatter, by its path or through require, defines no autocommand and attaches to no buffer; ten presses queue ten requests and, once all have returned, the preview shows the record trimmed, the form it started in", function()
  local trimmed, full = forms_of_an_array_of_25_numbers()
  open_jsonl_file_with_the_previous_preview_forgotten({ '{"id":1}', _J.json_array_of_numbers(25), '{"id":3}' }, 2)
  local preview_window = _J.open_preview()
  _J.wait_for_preview_lines(preview_window, trimmed)
  _J.run_scheduled_callbacks()
  local autocommands_before = _J.autocommands_on(_J.EVERY_EVENT)
  ---@type string[]
  local presses = {}

  --- Presses `<leader>jR` once, and waits for `expected` when given, counting
  --- the work the press starts and the calls on the record source it hands
  --- to `toggle_full`.
  ---@param expected? string[]
  local function press(expected)
    local counts, source_calls = count_work_and_source_calls_during(function()
      if expected then
        _J.press_full_record_key_and_wait_for(preview_window, expected)
      else
        _J.type_keys("<leader>jR")
      end
    end)
    presses[#presses + 1] = ("queued %d, asked %d, fetched %s, formatter loaded %d, attached %d"):format(
      counts.requests,
      source_calls.asks,
      fetched_at_most_once(source_calls.fetches),
      counts.formatter_loads,
      counts.attaches
    )
  end

  press(full)
  press(trimmed)
  local requests = _J.count_worker_requests_during(function()
    for _ = 1, 10 do
      press()
    end
  end)
  _J.wait_for_every_request_to_return(requests)

  ---@type string[]
  local expected_presses = {}
  for index = 1, 12 do
    expected_presses[index] = "queued 1, asked 1, fetched at most once, formatter loaded 0, attached 0"
  end
  assert_deep_eq(presses, expected_presses, "each press, to the full form, back, then ten more:")
  assert_eq(requests.started, 10, "requests started by the ten presses:")
  assert_deep_eq(_J.preview_lines(preview_window), trimmed, "preview lines once the ten requests returned:")
  assert_deep_eq(loaded_config_modules(), { "andrew.jsonl", "andrew.jsonl.record_preview" }, "modules after the presses:")
  assert_deep_eq(_J.autocommands_on(_J.EVERY_EVENT), autocommands_before, "autocommands on any event:")
end)

test("with no preview open, <leader>jR queues exactly one worker request, and once it has returned the preview shows the record in full form, with no further request once the scheduled callbacks have run; the press asks the record source once which record the cursor is on and fetches that record once, as <leader>jr does when it opens the preview", function()
  --- Opens the preview on the second record of a fresh file by `open`, the
  --- opener of `key`, waits for `expected` and runs the scheduled callbacks,
  --- and describes the requests queued and the calls on the record source
  --- the key hands to the record preview meanwhile.
  ---@param key string
  ---@param open fun(): integer
  ---@param expected string[]
  ---@return string
  local function opening_by(key, open, expected)
    open_jsonl_file_with_the_previous_preview_forgotten({ '{"id":1}', _J.json_array_of_numbers(25), '{"id":3}' }, 2)
    local counts, source_calls = count_work_and_source_calls_during(function()
      _J.wait_for_preview_lines(open(), expected, nil, key .. ",")
      _J.run_scheduled_callbacks()
    end)
    return ("%s: queued %d, asked %d, fetched %d"):format(key, counts.requests, source_calls.asks, source_calls.fetches)
  end

  local trimmed, full = forms_of_an_array_of_25_numbers()
  -- One count spans the press, the wait and the scheduled callbacks, so a
  -- total of 1 leaves no room for a further request.
  assert_deep_eq({
    opening_by("<leader>jr", _J.open_preview, trimmed),
    opening_by("<leader>jR", _J.open_preview_in_full_form, full),
  }, {
    "<leader>jr: queued 1, asked 1, fetched 1",
    "<leader>jR: queued 1, asked 1, fetched 1",
  }, "opening the preview with each key, until the scheduled callbacks have run:")
end)

test("with the preview showing a record in full form, each of l, h, w, $ and 0 on it only asks which record the cursor is on: no record is fetched, no worker request is queued, the preview's lines, change count and title ending in · full stay as they were; one <leader>jR then shows the record trimmed, and with the record in full form again a move to another record after a sideways move on it is still followed and shows that record trimmed", function()
  local trimmed, full = forms_of_an_array_of_25_numbers()
  local file_window, preview_window, source_calls = open_preview_showing_record_2_in_full_form(_J.json_array_of_numbers(30))

  -- `w` from `[` lands on `1`, the column `l` reaches (`:help word`).
  assert_each_sideways_move_on_the_second_record_starts_nothing(file_window, preview_window, source_calls, {
    "l: cursor 2,1, asked 1, fetched 0, queued 0",
    "h: cursor 2,0, asked 1, fetched 0, queued 0",
    "w: cursor 2,1, asked 1, fetched 0, queued 0",
    "$: cursor 2,66, asked 1, fetched 0, queued 0",
    "0: cursor 2,0, asked 1, fetched 0, queued 0",
  })
  assert_eq(_J.title_in_winbar(preview_window), "record 2 of 3 · 67 B · full", "title after the moves:")

  _J.press_full_record_key_and_wait_for(preview_window, trimmed)
  _J.run_scheduled_callbacks()
  assert_eq(_J.title_in_winbar(preview_window), "record 2 of 3 · 67 B · trimmed in 1 place", "title after one <leader>jR:")

  -- Back in full form, then a sideways move on it, so that the move to
  -- another record follows a sideways move on a record in full form, and the
  -- trimmed form of the record moved to is the move's doing. `$` from column
  -- 0 moves the cursor (`:help $`); its ask is made before the count below.
  _J.press_full_record_key_and_wait_for(preview_window, full)
  _J.run_scheduled_callbacks()
  _J.move_in_the_file("$")
  _J.run_scheduled_callbacks()
  assert_the_move_to_record_3_is_followed(preview_window, source_calls, lines_of_an_array_of_numbers(20, "… 10 more items"))
  assert_eq(_J.title_in_winbar(preview_window), "record 3 of 3 · 82 B · trimmed in 1 place", "title after the move to record 3:")
end)

test("with the preview showing a record in full form, a TextChanged, TextChangedI or TextChangedP event sent with nothing changed, or after an edit to another record made without moving the cursor, asks which record the cursor is on once, fetches it at most once, queues no worker request and leaves the preview's lines, change count and title ending in · full as they were; a record removed after it, then two added, leave the lines as they were and queue no request, the title giving the new count and still ending in · full; an edit that changes the record's text then queues exactly one worker request and shows it in full form", function()
  local file_window, preview_window, source_calls = open_preview_showing_record_2_in_full_form('{"id":3}')
  local file_buffer = vim.api.nvim_win_get_buf(file_window)

  assert_each_text_change_starts_nothing(preview_window, source_calls, {
    { event = "TextChanged" },
    { event = "TextChangedI" },
    { event = "TextChangedP" },
    {
      label = "an edit to record 3, then TextChanged",
      event = "TextChanged",
      edit = function()
        vim.api.nvim_buf_set_lines(file_buffer, 2, 3, true, { '{"id":33}' })
      end,
    },
  }, {
    "TextChanged: asked 1, fetched at most once, queued 0, change count kept, title record 2 of 3 · 67 B · full",
    "TextChangedI: asked 1, fetched at most once, queued 0, change count kept, title record 2 of 3 · 67 B · full",
    "TextChangedP: asked 1, fetched at most once, queued 0, change count kept, title record 2 of 3 · 67 B · full",
    "an edit to record 3, then TextChanged: asked 1, fetched at most once, queued 0, change count kept, title record 2 of 3 · 67 B · full",
  })
  assert_deep_eq(
    vim.api.nvim_buf_get_lines(file_buffer, 0, -1, true),
    { '{"id":1}', _J.json_array_of_numbers(25), '{"id":33}' },
    "the file's records after the edit:"
  )
  assert_deep_eq(vim.api.nvim_win_get_cursor(file_window), { 2, 0 }, "cursor in the file:")

  -- A count that changes makes the title be written again, so its ending
  -- ` · full` shows that the record is still wanted in full form.
  assert_a_record_removed_then_two_added_keep_the_lines(file_buffer, preview_window, {
    "record 2 of 2 · 67 B · full",
    "record 2 of 4 · 67 B · full",
  })

  -- 26 numbers: their trimmed form ends in a trim marker, so the wait for
  -- every number fails when the edited record is shown trimmed.
  local counts_of_the_edit = count_work_during(function()
    vim.api.nvim_buf_set_lines(file_buffer, 1, 2, true, { _J.json_array_of_numbers(26) })
    vim.api.nvim_exec_autocmds("TextChanged", {})
    _J.wait_for_preview_lines(preview_window, lines_of_an_array_of_numbers(26))
    _J.run_scheduled_callbacks()
  end)

  assert_eq(counts_of_the_edit.requests, 1, "worker requests for the edit that changes the record's text:")
  assert_eq(_J.title_in_winbar(preview_window), "record 2 of 4 · 70 B · full", "title after the edit that changes the record's text:")
end)

test("with the preview showing in full form a record whose one array has 50,000 items, 23 lines when trimmed, one redraw classifies the lines on screen, each once, no more than the window has rows, as many as for a full form of 5,000 lines; after G in the preview's window one redraw classifies only the lines then on screen and draws the last items in their colour; ten redraws of the whole screen queue no worker request and leave the preview's change count as it was", function()
  -- Strings, numbered as the items are, so that the coloured text tells the
  -- top of the full form from its end; strings, for the reason the header
  -- gives for reading keys and strings only.
  local item_format = '"v%05d"'
  ---@type { item_count: integer, marker: string }[]
  local shown_records = {
    { item_count = 4998, marker = "… 4,978 more items" },
    { item_count = 50000, marker = "… 49,980 more items" },
  }
  ---@type integer[]
  local counts_classified = {}
  local preview_window = 0
  ---@type string[]
  local full_lines_of_record = {}
  for _, shown in ipairs(shown_records) do
    ---@type string[]
    local items = {}
    for number = 1, shown.item_count do
      items[number] = item_format:format(number)
    end
    local record = "[" .. table.concat(items, ",") .. "]"
    local trimmed = lines_of_an_array_of_numbers(20, shown.marker, item_format)
    full_lines_of_record = lines_of_an_array_of_numbers(shown.item_count, nil, item_format)
    open_jsonl_file_with_the_previous_preview_forgotten({ '{"id":1}', record }, 2)
    preview_window = _J.open_preview()
    _J.wait_for_preview_lines(preview_window, trimmed)
    -- Draws the trimmed form, so that the redraw counted below draws the
    -- change of form and nothing left over from the opening.
    vim.cmd.redraw()
    _J.press_full_record_key_and_wait_for(preview_window, full_lines_of_record)

    local classified = lines_classified_by_a_redraw()

    assert_classified_lines_on_screen(preview_window, full_lines_of_record, classified, 1, #full_lines_of_record .. " lines in full form:")
    counts_classified[#counts_classified + 1] = #classified
  end
  assert_eq(counts_classified[2], counts_classified[1], "lines classified for a full form of 50,002 lines, as for one of 5,000:")

  local rows = vim.fn.winheight(preview_window)
  _J.type_keys("<C-w>lG<C-w>h")

  local classified_after_G = lines_classified_by_a_redraw()

  -- Read straight after the redraw, before anything could print over it.
  local coloured = _J.coloured_text_on_screen(preview_window, GROUPS_READ_ON_SCREEN)
  local first_on_screen = #full_lines_of_record - rows + 1
  ---@type string[]
  local expected_coloured = {}
  for line = first_on_screen, #full_lines_of_record - 1 do
    expected_coloured[#expected_coloured + 1] = ("line %d: " .. item_format .. " in JsonlRecordString"):format(line, line - 1)
  end
  -- A `G` that left the window where it was would redraw nothing and pass
  -- the checks after this one.
  assert_eq(vim.fn.line("w0", preview_window), first_on_screen, "after G, first line on screen:")
  assert_deep_eq(coloured, expected_coloured, "after G, coloured text:")
  assert_classified_lines_on_screen(preview_window, full_lines_of_record, classified_after_G, first_on_screen, "after G,")

  assert_ten_redraws_classify_and_queue_nothing(preview_window, vim.list_slice(full_lines_of_record, first_on_screen, #full_lines_of_record))
end)

_H.finish()
