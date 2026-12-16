-- tests/jsonl_record_preview_fixtures.lua
-- What the record preview's specs share: the bootstrap that makes this
-- checkout the one under test, the records of the fixture file, and the
-- helpers that build the text of a JSON array of numbers and of a record
-- slow to format in full form only, open a JSONL file, type keys, open the
-- record preview in either form or another window, press `<leader>jR` and
-- wait for the form it shows, read a winbar, read the colours a window's
-- text and the fold lines of its closed folds are drawn in on screen, list
-- the autocommands on some events or on all of them, count worker requests,
-- also during an action, wait for them to return, count the calls the
-- record preview makes on the record source a key hands it, and see which
-- of the record preview's operations a key calls.
-- Not a spec itself: its name does not end in `_spec.lua`,
-- so tests/run_all.lua does not run it.
--
-- Loading the file runs the bootstrap. The checkout is found from this file's
-- own path: it goes first on the runtime path and on `package.path`, and the
-- config directory (another checkout, from a git worktree) is taken off the
-- runtime path, so neither its ftplugin nor its modules are loaded. Loading
-- the file loads no module of the JSONL feature, so a spec can still check
-- what opening a JSONL file loads.
--
-- Usage:
--   ---@type JsonlRecordPreviewFixtures
--   local _J = dofile(spec_directory .. "/jsonl_record_preview_fixtures.lua")

local directory = (debug.getinfo(1, "S").source:gsub("^@", "")):match("^(.*)[/\\]")
-- A harness of its own, for its assertions only: a failed assertion raises,
-- and the spec's `test()` reports it as that case's failure.
---@type SpecHelper
local _H = dofile(directory .. "/spec_helper.lua")

--- What `dofile(... "/jsonl_record_preview_fixtures.lua")` returns; specs
--- annotate the local they assign it to with
--- `---@type JsonlRecordPreviewFixtures` (lua_ls cannot follow dofile).
---@class JsonlRecordPreviewFixtures
local M = {}

--- The checkout under test: the one this file lives in.
M.checkout = vim.fn.fnamemodify(directory, ":p:h:h")
vim.opt.runtimepath:remove(vim.fn.stdpath("config") --[[@as string]])
vim.opt.runtimepath:remove(vim.fn.stdpath("config") .. "/after")
vim.opt.runtimepath:prepend(M.checkout)
package.path = M.checkout .. "/lua/?.lua;" .. M.checkout .. "/lua/?/init.lua;" .. package.path
vim.cmd("filetype plugin on")
-- The first `nvim__inspect_cell()` of a session starts the highlight state
-- it reads ("this will not return hlstate first time",
-- `:help nvim__inspect_cell()`), and the colours read in the reading pass it
-- begins are wrong. Called once here, so that `coloured_text_on_screen`
-- reads the colours of the redraw before it from its first call on.
vim.api.nvim__inspect_cell(1, 0, 0)

--- How long a case waits for the preview to show a record before it fails.
M.RESULT_LIMIT_MS = 5000

--- Every event Neovim has, for a case that looks for an autocommand defined
--- on any event: `nvim_get_autocmds()` asks for at least one key
--- (`:help nvim_get_autocmds()`), so the events are named, all of them, as
--- `getcompletion()` lists them (`:help getcompletion()`).
---@type vim.api.keyset.events[]
M.EVERY_EVENT = vim.fn.getcompletion("", "event") --[[@as vim.api.keyset.events[] ]]

--- One line per autocommand on one of `events`: its event, its group, its
--- buffer or pattern, and its description or command. With `with_ids`, the
--- line begins with the autocommand's id, which tells it from one deleted
--- and defined again.
---@param events vim.api.keyset.events[]
---@param with_ids? boolean
---@return string[]
function M.autocommands_on(events, with_ids)
  ---@type string[]
  local described = {}
  for _, autocommand in ipairs(vim.api.nvim_get_autocmds({ event = events })) do
    local line = string.format(
      "%s %s %s %s",
      autocommand.event,
      tostring(autocommand.group_name),
      autocommand.buf and ("buffer " .. autocommand.buf) or ("pattern " .. tostring(autocommand.pattern)),
      autocommand.desc or autocommand.command or ""
    )
    described[#described + 1] = with_ids and ("id " .. tostring(autocommand.id) .. " " .. line) or line
  end
  return described
end

--- Edits the JSONL file `path`, or a new temporary one, holding `records`,
--- one per line, as the only window, with the cursor on record
--- `cursor_record`.
---@param records string[]
---@param cursor_record integer
---@param path? string
---@return integer file_window
function M.open_jsonl_file(records, cursor_record, path)
  vim.cmd("silent! only")
  vim.cmd("silent! %bwipeout!")
  path = path or vim.fn.tempname() .. ".jsonl"
  vim.fn.writefile(records, path)
  vim.cmd.edit(vim.fn.fnameescape(path))
  vim.api.nvim_win_set_cursor(0, { cursor_record, 0 })
  return vim.api.nvim_get_current_win()
end

--- Types `keys` as a user would, mappings included, and runs them.
---@param keys string
function M.type_keys(keys)
  vim.api.nvim_feedkeys(vim.keycode(keys), "mx", false)
end

--- Types `keys` in the file, then sends `CursorMoved`, which script mode does
--- not send after a motion (`:help CursorMoved`).
---@param keys string
function M.move_in_the_file(keys)
  M.type_keys(keys)
  vim.api.nvim_exec_autocmds("CursorMoved", {})
end

--- Runs `action` and returns the window it added; raises if it added none.
---@param what string what `action` does, for the error
---@param action fun()
---@return integer window
function M.window_added_by(what, action)
  ---@type table<integer, boolean>
  local was_open = {}
  for _, window in ipairs(vim.api.nvim_list_wins()) do
    was_open[window] = true
  end
  action()
  for _, window in ipairs(vim.api.nvim_list_wins()) do
    if not was_open[window] then
      return window
    end
  end
  error(what .. " added no window")
end

--- Presses `<leader>jr` and returns the window it added.
---@return integer preview_window
function M.open_preview()
  return M.window_added_by("<leader>jr", function()
    M.type_keys("<leader>jr")
  end)
end

--- Presses `<leader>jR` with no preview open and returns the window it added.
---@return integer preview_window
function M.open_preview_in_full_form()
  return M.window_added_by("<leader>jR", function()
    M.type_keys("<leader>jR")
  end)
end

--- Opens a window on a new listed buffer below `window`, without focus: an
--- ordinary window other than the file's and the preview's. Returns it.
---@param window integer
---@return integer
function M.open_another_window_below(window)
  return vim.api.nvim_open_win(vim.api.nvim_create_buf(true, false), false, { split = "below", win = window })
end

--- Whether `window` shows a winbar (`:help getwininfo()`).
---@param window integer
---@return boolean
function M.has_winbar(window)
  return vim.fn.getwininfo(window)[1].winbar == 1
end

--- The title of the preview in `window`: its winbar as Neovim evaluates it
--- for display (`:help nvim_eval_statusline()`), whole. Evaluated for a
--- window, a winbar is cut to the window's width, from the left (`:help
--- 'statusline'`, `<`), and the specs' 80-column screen gives the preview 39
--- columns, fewer than a title with every part takes.
---@param window integer
---@return string
function M.title_in_winbar(window)
  return vim.api.nvim_eval_statusline(vim.wo[window].winbar, { winid = window, use_winbar = true, maxwidth = 1000 }).str
end

--- The lines of the buffer `window` shows.
---@param window integer
---@return string[]
function M.preview_lines(window)
  return vim.api.nvim_buf_get_lines(vim.api.nvim_win_get_buf(window), 0, -1, false)
end

--- Waits, at most `RESULT_LIMIT_MS`, for `window` to show exactly `expected`,
--- then asserts it, so that a failure shows what the window holds. Calls
--- `when_first_shown`, when given, inside the waiting condition, on its
--- first call that finds the lines. `moment`, when given, begins the
--- failure message.
---@param window integer
---@param expected string[]
---@param when_first_shown? fun()
---@param moment? string when, for the failure message
function M.wait_for_preview_lines(window, expected, when_first_shown, moment)
  vim.wait(M.RESULT_LIMIT_MS, function()
    if not _H.deep_equal(M.preview_lines(window), expected) then
      return false
    end
    if when_first_shown then
      when_first_shown()
    end
    return true
  end, 10)
  _H.assert_deep_eq(M.preview_lines(window), expected, (moment and moment .. " " or "") .. "preview lines:")
end

--- Runs, at most `RESULT_LIMIT_MS`, what is already scheduled with
--- `vim.schedule()`: in script mode a scheduled callback runs only inside
--- `vim.wait()`.
function M.run_scheduled_callbacks()
  local ran = false
  vim.schedule(function()
    ran = true
  end)
  vim.wait(M.RESULT_LIMIT_MS, function()
    return ran
  end)
end

--- The text of `window`'s buffer drawn in a colour on screen, as the last
--- redraw left it: one entry per run of adjacent characters of a line drawn
--- in one colour, in order, such as `line 2: "name" in JsonlRecordKey`. A
--- colour is named after the group of `groups` that resolves to it
--- (`:help nvim_get_hl()`, with `link = false`), otherwise written
--- `#rrggbb`. A character drawn with no foreground colour is uncoloured and
--- left out, and so is one not on screen (`:help screenpos()` gives row 0
--- for it): only the lines from the first on screen through the one after
--- the last complete one are read, since no other has a character on
--- screen. A character's colour is read off every cell it takes on the
--- screen grid (`:help nvim__inspect_cell()`): from the first screen column
--- `screenpos()` gives it, over as many cells as `:help nvim_strwidth()`
--- counts, so that both cells of a character two cells wide are read. Its
--- `endcol` is not used: for a blank where 'linebreak' breaks a row it runs
--- on over the row's trailing cells (observed). When the cells differ, the
--- character's colour is each cell's joined by `+`, `none` for an
--- uncoloured one, so that a character drawn half in a colour is a run of
--- its own.
---
--- The lines of a closed fold are not on screen: `screenpos()` gives any
--- position in one "the screen position of the first character", that of
--- the fold's fold line. So they are not read as text; the fold line is,
--- cell by cell, being one row filled to the window's width
--- (`:help fold-foldtext`), from the first column of the window's text on:
--- one entry per run of adjacent cells drawn in one colour, such as
--- `fold line of lines 3 to 4:     +-- 2 lines··· in Folded`, each cell's
--- text as the grid holds it, a run of uncoloured cells left out.
---
--- It never redraws: the caller runs `:redraw` first, and prints nothing
--- between that and this, since in script mode a print is drawn on the same
--- screen. Raises when a group of `groups` resolves to no colour, or two of
--- them to the same one.
---@param window integer
---@param groups string[]
---@return string[]
function M.coloured_text_on_screen(window, groups)
  ---@type table<integer, string>
  local group_of_colour = {}
  for _, group in ipairs(groups) do
    local colour = vim.api.nvim_get_hl(0, { name = group, link = false, create = false }).fg
    if colour == nil then
      error(group .. " resolves to no colour", 2)
    end
    if group_of_colour[colour] then
      error(("%s and %s resolve to one colour"):format(group_of_colour[colour], group), 2)
    end
    group_of_colour[colour] = group
  end

  --- The colour of the cell in screen row `row` and screen column `column`,
  --- both counted from 1, named as above, `none` for an uncoloured one, and
  --- the text the cell holds.
  ---@param row integer
  ---@param column integer
  ---@return string colour
  ---@return string text
  local function cell_on_screen(row, column)
    local cell = vim.api.nvim__inspect_cell(1, row - 1, column - 1)
    local foreground = (cell[2] --[[@as { foreground: integer? }]]).foreground
    return foreground and (group_of_colour[foreground] or ("#%06x"):format(foreground)) or "none",
      cell[1] --[[@as string]]
  end

  ---@type string[]
  local coloured = {}
  -- What the run being read belongs to: `line 2`, or the fold line of a
  -- closed fold.
  local run_place = ""
  ---@type string?
  local run_colour = nil
  local run_text = ""
  local function end_run()
    if run_colour then
      coloured[#coloured + 1] = ("%s: %s in %s"):format(run_place, run_text, run_colour)
    end
    run_colour, run_text = nil, ""
  end
  --- Adds `text`, drawn in `colour`, nil for uncoloured, to the run being
  --- read, or ends that run and starts another when its colour differs.
  ---@param colour string?
  ---@param text string
  local function add_to_run(colour, text)
    if colour ~= run_colour then
      end_run()
      run_colour = colour
    end
    run_text = run_text .. text
  end

  local buffer = vim.api.nvim_win_get_buf(window)
  local window_info = vim.fn.getwininfo(window)[1]
  -- `w$` is the "last line visible" (`:help getpos()`), but not a line shown
  -- only in part, wrapped past the window's last row (observed): read it too.
  local first_line = vim.fn.line("w0", window)
  local last_line = math.min(vim.fn.line("w$", window) + 1, vim.api.nvim_buf_line_count(buffer))
  local line_number = first_line
  while line_number <= last_line do
    -- Both answer for the current window (`:help foldclosed()`).
    ---@type integer[]
    local closed_fold = vim.api.nvim_win_call(window, function()
      return { vim.fn.foldclosed(line_number), vim.fn.foldclosedend(line_number) }
    end)
    if closed_fold[1] ~= -1 then
      run_place = ("fold line of lines %d to %d"):format(closed_fold[1], closed_fold[2])
      local row = vim.fn.screenpos(window, closed_fold[1], 1).row
      if row ~= 0 then
        for column = window_info.wincol + window_info.textoff, window_info.wincol + window_info.width - 1 do
          local colour, text = cell_on_screen(row, column)
          add_to_run(colour ~= "none" and colour or nil, text)
        end
      end
      end_run()
      line_number = closed_fold[2] + 1
    else
      run_place = ("line %d"):format(line_number)
      local line = vim.api.nvim_buf_get_lines(buffer, line_number - 1, line_number, true)[1]
      local starts = vim.str_utf_pos(line)
      for index, start in ipairs(starts) do
        local character = line:sub(start, (starts[index + 1] or #line + 1) - 1)
        local position = vim.fn.screenpos(window, line_number, start)
        ---@type string?
        local colour = nil
        if position.row ~= 0 then
          ---@type string[]
          local cell_colours = {}
          for column = position.col, position.col + vim.api.nvim_strwidth(character) - 1 do
            cell_colours[#cell_colours + 1] = (cell_on_screen(position.row, column))
          end
          ---@param cell_colour string
          ---@return boolean
          local function is_the_first_cell_colour(cell_colour)
            return cell_colour == cell_colours[1]
          end
          if vim.iter(cell_colours):all(is_the_first_cell_colour) then
            colour = cell_colours[1] ~= "none" and cell_colours[1] or nil
          else
            colour = table.concat(cell_colours, "+")
          end
        end
        add_to_run(colour, character)
      end
      end_run()
      line_number = line_number + 1
    end
  end
  return coloured
end

---@class JsonlWorkerRequests
---@field started integer worker requests started since the counting began
---@field returned integer of those, how many have returned so far

--- Counts, from now on, the worker requests started at `vim.uv.new_work()`,
--- and those that have returned: each one once the real after-work callback
--- has run (`:help luv_work_ctx_t:queue()`). Returns the counts, which keep
--- rising, and a function that puts `vim.uv.new_work` back; a request
--- started before that keeps being counted when it returns.
---@return JsonlWorkerRequests requests
---@return fun() put_back
function M.count_worker_requests()
  ---@type JsonlWorkerRequests
  local requests = { started = 0, returned = 0 }
  local real_new_work = vim.uv.new_work
  ---@param work_callback string|fun(...: uv.threadargs)
  ---@param after_work_callback fun(...: uv.threadargs)
  ---@return uv.luv_work_ctx_t
  ---@diagnostic disable-next-line: duplicate-set-field
  vim.uv.new_work = function(work_callback, after_work_callback)
    requests.started = requests.started + 1
    ---@param ... uv.threadargs
    return real_new_work(work_callback, function(...)
      after_work_callback(...)
      requests.returned = requests.returned + 1
    end)
  end
  return requests, function()
    vim.uv.new_work = real_new_work
  end
end

--- Runs `action` and counts the worker requests it starts, at
--- `vim.uv.new_work()`. The table returned keeps counting, after `action`, the
--- requests that return (`count_worker_requests`). `vim.uv.new_work` is put
--- back right after `action`, also when it raises.
---@param action fun()
---@return JsonlWorkerRequests
function M.count_worker_requests_during(action)
  local requests, put_back = M.count_worker_requests()
  local ok, err = pcall(action)
  put_back()
  if not ok then
    error(err, 0)
  end
  return requests
end

--- Waits, at most `RESULT_LIMIT_MS`, until every request in `requests` has
--- returned, asserts it, and then lets what their results scheduled run: a
--- result is written by a `vim.schedule()` callback, which may not have run
--- yet when its request has returned.
---@param requests JsonlWorkerRequests
function M.wait_for_every_request_to_return(requests)
  vim.wait(M.RESULT_LIMIT_MS, function()
    return requests.returned == requests.started
  end, 10)
  _H.assert_eq(requests.returned, requests.started, "requests returned:")
  M.run_scheduled_callbacks()
end

--- The text of a JSON array of the numbers 1 to `count`: `[1,2,...,count]`.
---@param count integer
---@return string
function M.json_array_of_numbers(count)
  ---@type string[]
  local numbers = {}
  for number = 1, count do
    numbers[number] = tostring(number)
  end
  return "[" .. table.concat(numbers, ",") .. "]"
end

--- The text of a record slow to format in full form only: one array of
--- 99,998 numbers, 588,883 bytes (`575 KB` in the title), whose trimmed form
--- is 23 lines, trimmed in 1 place, and whose full form is 100,000 lines. The
--- formatter skips the hidden items of a long array without building output
--- for them, so its trimmed form is quick.
---@return string
function M.record_slow_to_format_in_full_form_only()
  return M.json_array_of_numbers(99998)
end

--- The records of the fixture file, given to `open_jsonl_file`. Record 1 is
--- small, with nothing to trim. Record 2, the fixture record, holds an array
--- of 30 items and a string of 2,500 characters, each longer than the
--- formatter's default limit, so that its trimmed form is trimmed in exactly
--- 2 places, and a key, a number, `true`, `false` and `null`. Record 3 holds a
--- long array of its own, of 25 items other than record 2's.
---@type string[]
M.FIXTURE_FILE_RECORDS = {
  '{"id":1}',
  '{"name":"fixture","items":'
    .. M.json_array_of_numbers(30)
    .. ',"text":"'
    .. ("x"):rep(2500)
    .. '","count":12,"ok":true,"off":false,"none":null}',
  '{"other":[' .. table.concat(vim.fn.range(101, 125), ",") .. "]}",
}

--- Presses `<leader>jR` in the current window and waits, as
--- `wait_for_preview_lines` does, for `preview_window` to show exactly
--- `expected`: the form the press asks for, as the caller formats it.
---@param preview_window integer
---@param expected string[]
function M.press_full_record_key_and_wait_for(preview_window, expected)
  M.type_keys("<leader>jR")
  M.wait_for_preview_lines(preview_window, expected)
end

---@alias JsonlRecordPreviewOperation "toggle"|"toggle_full"

--- Runs `action` with the record preview's `toggle` and `toggle_full`
--- wrapped, with their real signatures, so that each call first hands
--- `on_call` the operation's name and the record source, and then runs the
--- real operation. A key builds a fresh record source on each press and
--- hands it to the loaded module's `toggle` or `toggle_full` (`:help
--- package.loaded`), so a wrapper there sees the key's call. Both are put
--- back afterwards, also when `action` raises.
---@param action fun()
---@param on_call fun(operation: JsonlRecordPreviewOperation, source: JsonlRecordSource)
function M.with_the_record_preview_operations_wrapped(action, on_call)
  local record_preview = require("andrew.jsonl.record_preview")
  local real_toggle, real_toggle_full = record_preview.toggle, record_preview.toggle_full
  ---@param source JsonlRecordSource
  ---@diagnostic disable-next-line: duplicate-set-field
  record_preview.toggle = function(source)
    on_call("toggle", source)
    real_toggle(source)
  end
  ---@param source JsonlRecordSource
  ---@diagnostic disable-next-line: duplicate-set-field
  record_preview.toggle_full = function(source)
    on_call("toggle_full", source)
    real_toggle_full(source)
  end
  local ok, err = pcall(action)
  record_preview.toggle, record_preview.toggle_full = real_toggle, real_toggle_full
  if not ok then
    error(err, 0)
  end
end

---@class JsonlRecordSourceCalls
---@field asks integer calls of the source's record_number_at_cursor()
---@field fetches integer calls of the source's record()

--- Runs `action` with every record source that the record preview's `toggle`
--- or `toggle_full` is handed meanwhile wrapped, with its real signatures, so
--- that every call the record preview makes on it, then and on later events,
--- is counted. Returns the counts, which a case resets field by field: the
--- wrappers keep this table. The record preview's operations are wrapped,
--- and put back, by `with_the_record_preview_operations_wrapped`.
---@param action fun()
---@return JsonlRecordSourceCalls source_calls
function M.counting_source_calls_during(action)
  ---@type JsonlRecordSourceCalls
  local source_calls = { asks = 0, fetches = 0 }
  ---@param _ JsonlRecordPreviewOperation
  ---@param source JsonlRecordSource
  local function count_calls_on(_, source)
    local real_record_number_at_cursor, real_record = source.record_number_at_cursor, source.record
    ---@return integer?
    source.record_number_at_cursor = function()
      source_calls.asks = source_calls.asks + 1
      return real_record_number_at_cursor()
    end
    ---@param record_number integer
    ---@return JsonlRecord
    source.record = function(record_number)
      source_calls.fetches = source_calls.fetches + 1
      return real_record(record_number)
    end
  end
  M.with_the_record_preview_operations_wrapped(action, count_calls_on)
  return source_calls
end

--- Presses `<leader>jr` with the record source the key builds wrapped, as
--- `counting_source_calls_during` wraps it. Returns the window the key added
--- and the counts.
---@return integer preview_window
---@return JsonlRecordSourceCalls source_calls
function M.open_preview_counting_source_calls()
  local preview_window = 0
  local source_calls = M.counting_source_calls_during(function()
    preview_window = M.open_preview()
  end)
  return preview_window, source_calls
end

return M
