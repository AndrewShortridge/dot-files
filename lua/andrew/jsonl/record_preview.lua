-- =============================================================================
-- Record preview: one record of a JSONL file, formatted, beside the file
-- =============================================================================
-- Toggled with a record source, it owns the preview's buffer and window, and
-- knows which file's preview is open. Each file has a preview of its own: two
-- files on screen can each have theirs open, and opening, following or
-- closing one, or a result arriving for it, never touches another's. It takes
-- everything it shows from
-- that source and never reads the lines of the source's buffer, so it has no
-- branch for a raw JSONL buffer, whose source the entry module builds, nor
-- for any other source. It opens beside the window it is toggled from. While
-- open, it follows the cursor of the source's buffer to another record, and
-- shows the record under the cursor again after a text change, as the buffer
-- holds it, saved or not,
-- formatting it again only when its text differs from the text last started
-- showing, or the form its number gives it differs from the form it was last
-- started showing in (Full form, below): otherwise only the title is brought
-- up to date, since a record added or removed elsewhere changes the count and
-- may change the number. A
-- cursor on no record, which the source answers with none, leaves the preview
-- as it is, fetching nothing, so a gap between records never blanks it. The
-- record is formatted in a worker thread, whatever its size; the main thread
-- unpacks the lines and writes them into the preview's buffer, and colours
-- the lines a redraw draws, as below. Every
-- request carries a serial number, and only the result of the latest one is
-- written, so results arriving in any order leave the preview on the record
-- the cursor ended on, in the form asked for last. Each record, and each
-- form of it, is shown from its first line, wherever the previous one was
-- scrolled to. A record that is not valid JSON is never
-- formatted: the preview shows the decoder's message for it instead. A blank
-- record is shown as one empty line, decided on the main thread from its text
-- alone, with no request to a worker thread. Its title, the winbar of its
-- window, names the record and the file's record count and gives the
-- record's size in readable units, then, for a record the formatter trimmed,
-- in how many places, as the formatter counted them in the worker thread,
-- and, for a record that is not valid JSON, ends in ` · not valid JSON`
-- instead, and for a blank record in ` · empty line`. It is written together
-- with the record's lines, so it never names a record, or a form, the body
-- is not showing. When the formatter itself raises in the worker thread, or
-- cannot
-- be loaded there, the body is the error it raised, under a title ending in
-- ` · formatting failed`, never ` · not valid JSON`: the fault is this
-- config's, not the record's. Its buffer is a scratch buffer that belongs to
-- the preview alone: not listed, not modifiable by the reader, never a file,
-- and wiped once it leaves its window, so closing the preview leaves no
-- buffer behind. It is named after its file, `<file> [record]`, as a label
-- only: nothing is ever written under that name. It has a filetype of its
-- own, `jsonl-record`, so no language server, linter, formatter or parser
-- attaches to it, nor the JSONL filetype plugin; it colours and folds its
-- own lines, as below.
-- `q` in its window closes it, as this config's other panels close, and
-- leaves focus in the file's window; so does `<leader>jr`, the key that
-- toggles it in the file, which never opens a preview of the preview. It
-- closes too once its file is no longer shown in any window, another file
-- opened in the file's window or that window closed, so no panel is left
-- beside a file not on screen, and once the file's buffer is wiped out, also
-- when Neovim reuses it for another file; a preview the wipe left as the last
-- window has its buffer wiped instead, and Neovim shows another buffer there.
-- Those closes wait until the window or buffer being torn down has finished.
-- `:q`, `:wq` or `ZZ` in the file's last window closes the preview at once,
-- before the quit is carried out, so the quit goes ahead and quits Neovim
-- when no other window is open, rather than leaving the preview as the last
-- window. A preview closed by hand, with `:close` or `CTRL-W c` in its
-- window, `:only` from the file, or its buffer wiped out, is forgotten once
-- that teardown has finished: it no longer follows the file, and the next
-- `<leader>jr` in the file opens a preview rather than closing the one
-- already gone. A result is written only while the preview that started its
-- request is still the file's preview, so one arriving after the preview
-- closed, or was closed and opened again, changes nothing. Quitting Neovim
-- while a record is being formatted waits for that request, which cannot be
-- cancelled, and exits cleanly: its result is never written.
--
-- Full form. A record is shown in one of two forms: trimmed, formatted with
-- the formatter's default limits, its long arrays and strings cut with trim
-- markers, or in full form, formatted with no limits, so that nothing is
-- trimmed at any depth. The formatter is the same, called in a worker thread
-- in both: the request says which form is wanted, and the worker thread
-- chooses the limits. "Toggle full", `M.toggle_full`, is the preview's second
-- operation beside "toggle", `M.toggle`; the entry module binds it to
-- `<leader>jR` as it binds `toggle` to `<leader>jr`. On an open preview it
-- shows the record under the cursor in full form, or trimmed again when that
-- record is the one last started showing and is in full form, so a second
-- press returns to the trimmed form. It asks the record source which record
-- the cursor is on, never takes the one shown, so a press typed ahead of a
-- move's event shows the record moved to; with the cursor on no record it
-- leaves the preview as it is. On a closed preview, one closed by hand and
-- not yet forgotten included, it opens the preview `toggle` opens, and the
-- first and only formatting request is for the full form: the trimmed form
-- is neither asked for nor shown on the way. Inside the preview's window
-- `<leader>jR` changes the form of the record the preview shows, without
-- asking the record source, and focus stays there, as it stays in the file
-- when the key is pressed there. A change of form keeps the preview's window
-- and buffer and starts one formatting request. "Full" belongs to the
-- record being shown, never to the preview or the module: it is kept beside
-- the record last started showing and written only when a record starts
-- showing. It goes with the record's number: an edit to the record keeps it,
-- and a sideways move along the record starts nothing; a move to another
-- record clears it, so the record is trimmed when the cursor comes back
-- to it, and so does a record added or removed above it, which gives its
-- text another number. A preview `toggle` opens shows its record trimmed,
-- whatever the preview before it showed, and the previews of two files
-- each keep their own form. In full form the title ends in ` · full`,
-- where the trimmed form gives its count of trimmed places, so a title
-- never has both, and the trimmed form gives the count again. The number,
-- the record count and the size, that of the record's text, are the same in
-- both forms, and the titles of a record that is not valid JSON, of a blank
-- record and of a formatter failure do not change: ` · not valid JSON`,
-- ` · empty line` and ` · formatting failed` stand alone in either form,
-- and a blank record makes no request in either. There is no confirmation
-- prompt and no size limit: the size in the title is the warning.
--
-- Colouring. A line of formatted JSON is coloured from the formatter's token
-- kinds: each span the formatter's `spans()` finds in it is drawn in the
-- highlight group `M.HIGHLIGHT_OF_TOKEN_KIND` gives its kind, and what no
-- span covers, punctuation and indentation, is never coloured. That table
-- is the one place the five highlight groups, one per token kind, and the
-- standard group each links to are written, so the colours are the
-- colourscheme's; the groups are defined when the module loads and again
-- after every colourscheme change. The colours are made during a redraw,
-- by the module's one redraw hook, and only for the lines that redraw
-- draws, as it draws each: a line scrolled into view is classified in the
-- redraw that draws it, a line off screen never, and a record is coloured
-- in the redraw that first draws it. Nothing is stored: each highlight
-- lasts for one redraw, and nothing is kept per line between redraws. The
-- formatter that classifies the lines is loaded on the main thread once,
-- when the module loads, besides the load in each worker thread. Not
-- coloured: the decoder's message for a record that is not valid JSON, the
-- error the formatter raised, the empty line of a blank record, a window
-- that shows no preview, and every line when the formatter cannot be
-- loaded on the main thread: the preview then works as before, uncoloured.
-- Both forms are coloured alike. The record on screen stays coloured while
-- the next one, or its other form, is being formatted.
--
-- Folding. The preview folds by indentation, which Neovim computes from the
-- lines themselves, with the formatter's two-space indent as the unit, so
-- every object and array, a trimmed array's marker line with its items, is
-- a fold as deep as it is nested; no fold expression and no parser run. Its
-- folding options are its window's local values, so the file's window and
-- windows split later keep their own. Every record, and each form of it,
-- appears with every fold open, whatever the record or form before it had:
-- folds closed with `za` or `zM`, or a fold level `zR` lowered to that
-- record's depth. The fold keys are
-- Neovim's own, never mappings of the preview (`KEYMAPS.md`). A closed fold
-- is drawn as its fold line: the indent of the fold's first line, then the
-- count of the lines it hides, `+-- 12 lines` (`+-- 1 line` for one, in
-- thousands grouped as the trim markers group them), filled to the
-- window's width, all of it in the colourscheme's `Folded`, never in the
-- five groups. Its fold text is `M.fold_text()`, whose comment says why it
-- is a field of the module.
--
-- Pinned by tests/jsonl_record_preview_spec.lua (behaviour, and what is
-- drawn on screen) and tests/jsonl_record_preview_perf_spec.lua (the lines a
-- redraw classifies and the work each step starts, counted, never timed).

local M = {}

--- A record as its record source gives it.
---@class JsonlRecord
---@field text string the record's text as the source holds it now, unsaved edits included
---@field number integer the record's number, counted from 1
---@field count integer how many records the source holds now

--- Where the records the preview shows come from, and the preview's only way
--- to them, so any buffer can supply records: a raw JSONL buffer, whose
--- source the entry module builds, and the transcript view, whose records are
--- not its lines.
---@class JsonlRecordSource
---@field buffer integer the buffer whose cursor chooses the record: the preview follows its cursor and its text changes, closes with it, and is named after it; its lines are never read
---@field record_number_at_cursor fun(): integer? the number of the record the cursor in `buffer` is on, or nil for none, which leaves the preview as it is; asked on every cursor move, so cheap, and only while the current window shows `buffer`
---@field record fun(record_number: integer): JsonlRecord the record of that number, asked only for a number `record_number_at_cursor` just gave

--- An open record preview.
---@class JsonlRecordPreview
---@field window integer the preview's window
---@field buffer integer the preview's buffer
---@field augroup integer the autocommands that make it follow the cursor and the edits, and close with the file
---@field shown_record JsonlRecord? the record last started showing, with the number and count the source last gave for its text
---@field is_shown_record_wanted_in_full boolean whether the record last started showing is wanted in full form, formatted with no limits, rather than trimmed
---@field title_ending string? what follows the size in the title of the record last started showing, once its lines are written; nil before
---@field latest_serial integer the serial number of the record last started showing; a request carries the one it was started with

--- The open record preview of each file, by the number of its source's buffer.
---@type table<integer, JsonlRecordPreview>
local preview_of_source = {}

--- The formatter beside this module, never one found through the runtime path
--- or the config directory, which could be another checkout's.
local JSON_FORMATTER_PATH = vim.fn.fnamemodify(debug.getinfo(1, "S").source:sub(2), ":p:h")
  .. "/json_formatter.lua"

--- What became of a request: the record formatted, rejected by the decoder,
--- or the formatter raised or could not be loaded in the worker thread. The
--- outcomes other than "formatted" are also the endings of their titles.
---@alias JsonlFormattingOutcome "formatted"|"not valid JSON"|"formatting failed"

--- Runs in a worker thread, which has a Lua state of its own and sees none of
--- this module's locals (`:help lua-loop-threading`): it uses no upvalues and
--- is given all it needs as arguments, which form is wanted too, as a boolean,
--- since a worker thread is handed no tables, so not the limits themselves
--- (`threadargs` in `:help luv-pseudo-types`). Returns the outcome and, when
--- formatted, the lines packed with `vim.mpack` (a worker thread hands back
--- strings, not tables) and how many places the formatter trimmed; when the
--- text is not JSON, the decoder's message; when the formatter failed, the
--- error it raised. It never raises: an error escaping a worker thread is
--- reported on the main thread as a `Luv thread:` error message, and the
--- after-work callback then gets no values at all. `dofile` is caught too,
--- since it raises for a file that is missing or does not compile
--- (`:help dofile()`, `:help pcall()`).
---@param formatter_path string
---@param text string
---@param is_wanted_in_full boolean formatted with no limits when true, with the formatter's default limits otherwise
---@return JsonlFormattingOutcome outcome
---@return string packed_lines_or_message the packed lines, the decoder's message, or the error raised
---@return integer? trimmed_places only when formatted
local function format_in_worker_thread(formatter_path, text, is_wanted_in_full)
  local is_json, message = pcall(vim.json.decode, text)
  if not is_json then
    return "not valid JSON", tostring(message)
  end
  local is_formatted, packed_lines_or_error, trimmed_places = pcall(function()
    ---@module "andrew.jsonl.json_formatter"
    local json_formatter = dofile(formatter_path)
    ---@type JsonTrimLimits?
    local limits = json_formatter.DEFAULT_LIMITS
    if is_wanted_in_full then
      limits = nil
    end
    local lines, places = json_formatter.format(text, limits)
    return vim.mpack.encode(lines), places
  end)
  if not is_formatted then
    return "formatting failed", tostring(packed_lines_or_error)
  end
  return "formatted", packed_lines_or_error, trimmed_places
end

--- How the spans of one token kind are drawn: a link, never a colour.
---@class JsonlTokenKindHighlight
---@field group string the highlight group the preview draws the kind's spans with
---@field link string the standard group `group` links to

--- The highlight group of each token kind, by the formatter's name for the
--- kind, and the standard group it links to, so that the preview takes its
--- colours from the colourscheme: a key is drawn in the colour the
--- colourscheme gives a property, as the `json` parser draws the same key in
--- the file. The only place a group or what it links to is written: defining
--- the groups and colouring a line both read it, and it is the module's field
--- so that a spec can walk it. A kind with no entry is drawn uncoloured.
---@type table<JsonTokenKind, JsonlTokenKindHighlight>
M.HIGHLIGHT_OF_TOKEN_KIND = {
  trimmed = { group = "JsonlRecordTrimmed", link = "DiagnosticInfo" },
  key = { group = "JsonlRecordKey", link = "@property" },
  string = { group = "JsonlRecordString", link = "@string" },
  number = { group = "JsonlRecordNumber", link = "@number" },
  literal = { group = "JsonlRecordLiteral", link = "@boolean" },
}

--- Defines the highlight group of each token kind as a link to its standard
--- group (`:help nvim_set_hl()`, `:help :hi-link`).
local function define_highlight_groups()
  for _, highlight in pairs(M.HIGHLIGHT_OF_TOKEN_KIND) do
    vim.api.nvim_set_hl(0, highlight.group, { link = highlight.link })
  end
end

-- Defined when the module loads, and again after every colourscheme change:
-- a colourscheme starts with `:highlight clear`, which removes the groups it
-- did not define, links included (`:help :hi-clear`), and `ColorScheme` is
-- sent once the colourscheme has loaded (`:help ColorScheme`). The groups are
-- defined again on the event rather than as `default` links that survive the
-- clear (`:help :hi-default`). One autocommand for the module, in a group of
-- its own and never in a preview's, so that forgetting a preview leaves it;
-- the group is cleared when it is created, so a module loaded again replaces
-- it (`:help nvim_create_augroup()`). The callback returns nothing: a truthy
-- return would delete the autocommand (`:help nvim_create_autocmd()`).
define_highlight_groups()
vim.api.nvim_create_autocmd("ColorScheme", {
  group = vim.api.nvim_create_augroup("jsonl-record-preview-highlight-groups", { clear = true }),
  desc = "Record preview: define its highlight groups again",
  callback = define_highlight_groups,
})

--- The buffers of the open previews that show formatted JSON, by number:
--- the only ones whose windows the redraw hook colours, so the decoder's
--- message is never coloured. Written by `show_lines`, with the lines. A
--- preview's is dropped when the preview is forgotten, and at once when its
--- buffer is wiped out by hand, before the deferred forget.
---@type table<integer, true>
local is_showing_formatted_json = {}

--- The formatter at `JSON_FORMATTER_PATH`, loaded on the main thread once,
--- when the module loads, for the spans of the lines a redraw draws, and
--- inside `pcall` as in the worker thread (`format_in_worker_thread`): nil
--- when it cannot be loaded, and nothing is coloured.
local is_formatter_loaded, formatter_or_error = pcall(dofile, JSON_FORMATTER_PATH)
---@module "andrew.jsonl.json_formatter"
local json_formatter = is_formatter_loaded and formatter_or_error or nil

-- The redraw hook: one for the module, never one per preview, since a
-- namespace has one and none can be removed
-- (`:help nvim_set_decoration_provider()`). For a window that shows no
-- preview's buffer, or a preview's buffer showing anything but formatted
-- JSON (the decoder's message, say), `on_win` returns false after one
-- lookup, which skips its lines before any is read or classified: `false`,
-- never nil, since only `false` skips them. For each line of a preview
-- drawn, `on_range` gives every span whose kind has a highlight group that
-- group, as an `ephemeral` mark, used for this redraw only and not kept in
-- the buffer (`:help nvim_buf_set_extmark()`), then returns the next line, as
-- `:help dir-decorate` does. A span's columns are byte offsets, as a mark's
-- are (`:help api-indexing`), so they are passed as they are, and a
-- character of several bytes before a span moves no colour. The namespace
-- is anonymous: a module loaded again then has a hook of its own beside the
-- first one's, where a named namespace would replace it and leave the
-- previews of the first load uncoloured (`:help nvim_create_namespace()`).
if json_formatter then
  local namespace = vim.api.nvim_create_namespace("")
  vim.api.nvim_set_decoration_provider(namespace, {
    on_win = function(_, _, buffer)
      return is_showing_formatted_json[buffer] == true
    end,
    ---@return integer skip_row
    on_range = function(_, _, buffer, row)
      local line = vim.api.nvim_buf_get_lines(buffer, row, row + 1, true)[1]
      for _, span in ipairs(json_formatter.spans(line)) do
        local highlight = M.HIGHLIGHT_OF_TOKEN_KIND[span.kind]
        if highlight then
          vim.api.nvim_buf_set_extmark(buffer, namespace, row, span.start_column, {
            end_col = span.end_column,
            hl_group = highlight.group,
            ephemeral = true,
          })
        end
      end
      return row + 1
    end,
  })
end

--- `byte_count` in readable units: bytes below 1,024 (`812 B`), whole
--- kilobytes rounded to the nearest, half up, below 1,024 KB (`3 KB`), and
--- megabytes with one decimal from there (`3.9 MB`). The unit is chosen from
--- the rounded kilobytes, so a size just under a megabyte is `1.0 MB`, never
--- `1024 KB`.
---@param byte_count integer
---@return string
local function readable_size(byte_count)
  if byte_count < 1024 then
    return ("%d B"):format(byte_count)
  end
  -- `%.0f` would round a half to even, as `printf` does (`:help
  -- string.format()`), so the nearest kilobyte is rounded half up by hand.
  local kilobytes = math.floor(byte_count / 1024 + 0.5)
  if kilobytes < 1024 then
    return ("%d KB"):format(kilobytes)
  end
  return ("%.1f MB"):format(byte_count / (1024 * 1024))
end

--- `part` as it follows the first part of a title: introduced by ` · `, as
--- every part of a title after the first is.
---@param part string
---@return string
local function title_part(part)
  return " · " .. part
end

--- The title of `record`: its number and the file's record count, as the
--- record source gave them with it, then its size. The size is that of the
--- record's text in bytes (`:help lua-length`), whatever the preview shows of
--- it, so a trimmed record reports its full size; it is known on the main
--- thread from the text alone. A winbar is a statusline format, where `%` is
--- special (`:help 'winbar'`, `:help 'statusline'`), so the title holds only
--- words, numbers and ` · ` and needs no escaping.
---@param record JsonlRecord
---@return string
local function title_of(record)
  return ("record %d of %d"):format(record.number, record.count)
    .. title_part(readable_size(#record.text))
end

--- The ending of a title that says in how many places the formatter trimmed
--- the record, ` · trimmed in 14 places`, singular for one place as the
--- formatter's own markers are (`… 1 more item`); empty when the formatter
--- trimmed nothing. `trimmed_places` is the count the formatter returned with
--- the lines, never a count of the markers they show.
---@param trimmed_places integer
---@return string
local function trimmed_places_ending(trimmed_places)
  if trimmed_places == 0 then
    return ""
  end
  return title_part(
    ("trimmed in %d place%s"):format(trimmed_places, trimmed_places == 1 and "" or "s")
  )
end

--- `4998` as `4,998`, grouped as the formatter's trim markers group their
--- counts (`… 37,907 more characters`).
---@param count integer
---@return string
local function with_thousands_separators(count)
  local grouped = tostring(count):reverse():gsub("(%d%d%d)", "%1,"):reverse()
  return (grouped:gsub("^,", ""))
end

--- The fold text of the closed fold being drawn: the indent of its first
--- line, which is the indent of every line it hides that is not nested
--- deeper, so the fold line keeps the depth the layout shows, then the count
--- of lines it hides, `+-- 12 lines`, singular for one line. It counts lines,
--- never members, and repeats nothing of the hidden lines' text; it does not
--- start with `…`, the sign of a trim marker, since a fold leaves nothing
--- out. `v:foldstart` and `v:foldend` are the fold's first and last line, and
--- the current window is the one that draws it (`:help fold-foldtext`). A
--- field of the module, since 'foldtext' is an expression that reaches it
--- by name, through `require`, the only way `v:lua` reaches a module's
--- function (`:help v:lua-call`); Neovim evaluates it only for a closed
--- fold being drawn.
---@return string
function M.fold_text()
  local line_count = vim.v.foldend - vim.v.foldstart + 1
  return (" "):rep(vim.fn.indent(vim.v.foldstart))
    .. ("+-- %s line%s"):format(
      with_thousands_separators(line_count),
      line_count == 1 and "" or "s"
    )
end

--- Whether the preview's window is still open and shows the preview's buffer:
--- a window closed meanwhile, or showing another buffer, is left alone.
---@param preview JsonlRecordPreview
---@return boolean
local function is_still_shown(preview)
  return vim.api.nvim_win_is_valid(preview.window)
    and vim.api.nvim_win_get_buf(preview.window) == preview.buffer
end

--- Writes the title of the record last started showing, with the number and
--- count the source last gave for it, into the winbar of the preview's
--- window, once its lines are written, so that the title never names a
--- record the body is not showing.
---@param preview JsonlRecordPreview
local function show_title(preview)
  local record, ending = preview.shown_record, preview.title_ending
  if record and ending and is_still_shown(preview) then
    -- The window's local value, like `:setlocal` (`:help vim.wo`), so the
    -- file's window never gets the title.
    vim.wo[preview.window][0].winbar = title_of(record) .. ending
  end
end

--- The preview's fold level, at which every fold is open: indentation folds
--- nest at most 20 deep (`:help 'foldnestmax'`), and only a fold of a higher
--- level is closed (`:help 'foldlevel'`).
local FOLD_LEVEL_WITH_EVERY_FOLD_OPEN = 20

--- Writes `lines` into the preview's buffer, if it still exists, and shows
--- them from the first line with every fold open, wherever the previous
--- record or form was scrolled to and whatever folds were closed in it,
--- under the title of the record last started showing ending in `ending`,
--- written in the same call so that the title and the body always describe
--- the same record. The title and the cursor are set only while the
--- preview's window still shows its buffer. `is_formatted_json` says
--- whether `lines` are the formatter's lines.
---@param preview JsonlRecordPreview
---@param lines string[]
---@param ending string
---@param is_formatted_json boolean
local function show_lines(preview, lines, ending, is_formatted_json)
  -- Only a wiped-out buffer is invalid; one only unloaded is still written
  -- (`:help nvim_buf_is_valid()`).
  if not vim.api.nvim_buf_is_valid(preview.buffer) then
    return
  end
  -- Not modifiable by the reader, but by the preview itself, since
  -- `nvim_buf_set_lines()` refuses a buffer that is not 'modifiable'.
  vim.bo[preview.buffer].modifiable = true
  vim.api.nvim_buf_set_lines(preview.buffer, 0, -1, false, lines)
  vim.bo[preview.buffer].modifiable = false
  -- Marked or unmarked in the same call as the lines, so the first redraw
  -- that draws them colours them or not as they are, and never the lines
  -- before them.
  is_showing_formatted_json[preview.buffer] = is_formatted_json or nil
  preview.title_ending = ending
  show_title(preview)
  if is_still_shown(preview) then
    -- Folds are not remembered from one record to the next: `zM` leaves the
    -- fold level at 0 (`:help zM`), `zR` at the deepest fold level of the
    -- record it was pressed on (`:help zR`), and folds closed by hand outlive
    -- a write of the lines. Writing the fold level applies it to every fold
    -- again, as `zX` does (`:help zX`), even at the value it already has
    -- (observed: `:help fold-foldlevel` speaks only of a change). A local
    -- value only, like `open()`'s (`:help vim.wo`). Written with the lines,
    -- never when a request starts, so the record on screen keeps its folds
    -- while the next one, or its other form, is being formatted.
    vim.wo[preview.window][0].foldlevel = FOLD_LEVEL_WITH_EVERY_FOLD_OPEN
    -- Also scrolls a window that is not the current one
    -- (`:help nvim_win_set_cursor()`), so focus stays in the file.
    vim.api.nvim_win_set_cursor(preview.window, { 1, 0 })
  end
end

--- Formats `text` in a worker thread, in the form the record last started
--- showing in `preview` is wanted in, and, once the result arrives, writes the
--- formatted lines, the decoder's message when `text` is not JSON, or the
--- error the formatter raised, into the preview's buffer under a title that
--- for formatted lines in the trimmed form says in how many places the
--- formatter trimmed them, for formatted lines in full form ends in
--- ` · full`, for the decoder's message ends in ` · not valid JSON`, and for
--- the error in ` · formatting failed`, if `serial` is still the preview's
--- latest and `preview` is still the preview of the file whose buffer is
--- `source_buffer`. The title's number and count are read when the result is
--- written, so a count changed meanwhile by a text change elsewhere is shown.
--- A request that is running cannot be cancelled (`:help uv.cancel()`;
--- `:help luv_work_ctx_t:queue()` returns no request to cancel), so a stale
--- one, or one whose preview has been closed since, is only ignored when it
--- returns.
---@param source_buffer integer
---@param preview JsonlRecordPreview
---@param serial integer
---@param text string
local function format_into(source_buffer, preview, serial, text)
  -- The form of this request, read when it starts, so the title names the
  -- form its lines were formatted in.
  local is_wanted_in_full = preview.is_shown_record_wanted_in_full
  vim.uv
    .new_work(
      format_in_worker_thread,
      -- Called with the values the worker thread returned (`:help
      -- luv_work_ctx_t:queue()`).
      ---@param outcome JsonlFormattingOutcome
      ---@param packed_lines_or_message string
      ---@param trimmed_places integer?
      function(outcome, packed_lines_or_message, trimmed_places)
        -- This callback runs in a fast event, where `vim.api` calls fail
        -- (`:help E5560`). Neovim quitting while the request runs waits for
        -- it, and this callback then runs as the main loop closes:
        -- `vim.schedule()` schedules nothing and returns an error message
        -- (`:help vim.schedule()`), left unread so the quit goes on cleanly.
        vim.schedule(function()
          -- Checked when writing, not when the result arrives: a move handled
          -- in between starts a later request. A closed preview is forgotten,
          -- and one opened again since is another preview, so the result of
          -- a request started before is never written into it.
          if serial == preview.latest_serial and preview_of_source[source_buffer] == preview then
            ---@type string[]
            local lines
            ---@type string
            local ending
            if outcome == "formatted" then
              lines = vim.mpack.decode(packed_lines_or_message) --[[@as string[] ]]
              -- Nothing is trimmed in full form, so `full` stands where the
              -- count of trimmed places stands in the trimmed form, and the
              -- title never has both. Chosen by the form, not by the count:
              -- a record with nothing to trim is still shown in full form.
              if is_wanted_in_full then
                ending = title_part("full")
              else
                ending = trimmed_places_ending(trimmed_places --[[@as integer]])
              end
            else
              -- The decoder's message or the error raised, under the outcome
              -- as the title's ending. An error can span lines, and a line
              -- given to `nvim_buf_set_lines()` must hold no newline. No
              -- trimmed count comes with a message.
              lines = vim.split(packed_lines_or_message, "\n", { plain = true })
              ending = title_part(outcome)
            end
            show_lines(preview, lines, ending, outcome == "formatted")
          end
        end)
      end
    )
    :queue(JSON_FORMATTER_PATH, text, is_wanted_in_full)
end

--- Starts showing `record` in `preview`, the preview of the file whose buffer
--- is `source_buffer`, in full form when `is_wanted_in_full`, trimmed
--- otherwise: formats it, or, when it is blank, shows it at once as one empty
--- line under a title ending in ` · empty line`.
---@param source_buffer integer
---@param preview JsonlRecordPreview
---@param record JsonlRecord
---@param is_wanted_in_full boolean
local function start_showing_record(source_buffer, preview, record, is_wanted_in_full)
  -- Set when showing starts, not when a result arrives, so that a second
  -- check before then (`WinEnter` is followed by `BufEnter`) starts no
  -- second formatting of the same record. The previous record's ending is
  -- dropped, so no title is written before this record's lines are. The
  -- form goes with the record: the only place it is written.
  preview.shown_record = record
  preview.is_shown_record_wanted_in_full = is_wanted_in_full
  preview.title_ending = nil
  local text = record.text
  -- Raised for a blank record too, so that the result of a request started
  -- before it changes nothing when it arrives.
  preview.latest_serial = preview.latest_serial + 1
  -- Blank as the formatter means it, which gives no lines for such a text;
  -- the decoder would reject it. Written as one empty line, not as no lines,
  -- which `:help nvim_buf_set_lines()` describes only as deleting lines. Its
  -- title has no trimmed part and no ` · not valid JSON`.
  if not text:find("%S") then
    show_lines(preview, { "" }, title_part("empty line"), false)
    return
  end
  format_into(source_buffer, preview, preview.latest_serial, text)
end

--- Whether the record of number `record_number` is the one last started
--- showing in `preview` and is wanted in full form. "Full" goes with the
--- record's number: an edit to its text leaves it, and a move to another
--- number does not carry it along, nor does a record added or removed above
--- it, which gives the same text another number.
---@param preview JsonlRecordPreview
---@param record_number integer
---@return boolean
local function is_shown_in_full(preview, record_number)
  local shown = preview.shown_record
  return shown ~= nil and record_number == shown.number and preview.is_shown_record_wanted_in_full
end

--- Shows in `preview` the record under the cursor of `source`, in full form
--- when `is_wanted_in_full` and trimmed otherwise, unless it is the record
--- last started showing or the cursor is on no record, either of which leaves
--- the preview as it is. Asking which record the cursor is on is cheap; only
--- another record is fetched and formatted.
---@param source JsonlRecordSource
---@param preview JsonlRecordPreview
---@param is_wanted_in_full boolean
local function show_record_at_cursor(source, preview, is_wanted_in_full)
  local record_number = source.record_number_at_cursor()
  local shown = preview.shown_record
  if not record_number or (shown and record_number == shown.number) then
    return
  end
  start_showing_record(source.buffer, preview, source.record(record_number), is_wanted_in_full)
end

--- Shows in `preview` the record under the cursor of `source` after a text
--- change. The event says only that something in the buffer changed
--- (`:help TextChanged`), so the record is fetched once and compared with
--- the record last started showing, not with the lines on screen, which can
--- still be an earlier record's while a request is running. It is shown
--- again when its text differs, or when the form `is_shown_in_full` gives it
--- differs from the form it was last started showing in; otherwise the lines
--- are kept and only the title is brought up to date, since a record added
--- or removed elsewhere changes the count and may change the record's
--- number. The form is compared here, not left to the cursor move of the
--- same edit: the text change can reach the preview first
--- (`:help CursorMoved`: "Not always triggered when there is typeahead"),
--- and the move then finds the number unchanged. With the cursor on no
--- record nothing is fetched and the preview stays as it is.
---@param source JsonlRecordSource
---@param preview JsonlRecordPreview
local function show_edited_record_at_cursor(source, preview)
  local record_number = source.record_number_at_cursor()
  if not record_number then
    return
  end
  local record = source.record(record_number)
  local shown = preview.shown_record
  local is_wanted_in_full = is_shown_in_full(preview, record_number)
  if
    shown
    and record.text == shown.text
    and is_wanted_in_full == preview.is_shown_record_wanted_in_full
  then
    preview.shown_record = record
    show_title(preview)
    return
  end
  start_showing_record(source.buffer, preview, record, is_wanted_in_full)
end

--- Forgets the record preview of the file whose buffer is `source_buffer`:
--- it is no longer the file's preview, its buffer is no longer coloured,
--- and its autocommands are deleted, buffer-local ones included, whose group
--- outlives a wiped buffer (`:help autocmd-buflocal`,
--- `:help nvim_del_augroup_by_id()`). Returns it.
---@param source_buffer integer
---@return JsonlRecordPreview
local function forget(source_buffer)
  local preview = preview_of_source[source_buffer]
  preview_of_source[source_buffer] = nil
  is_showing_formatted_json[preview.buffer] = nil
  vim.api.nvim_del_augroup_by_id(preview.augroup)
  return preview
end

--- Closes the record preview of the file whose buffer is `source_buffer`, and
--- forgets it first, so that a close that fails never leaves the file with a
--- preview it cannot open again. Forced, like `:close!`, so the preview's
--- buffer never keeps its window open (`:help nvim_win_close()`).
---@param source_buffer integer
local function close(source_buffer)
  vim.api.nvim_win_close(forget(source_buffer).window, true)
end

--- The windows of `windows` that show the buffer `buffer`, in their order;
--- empty when none does (`:help win_findbuf()` points Lua to
--- `nvim_win_get_buf()`).
---@param buffer integer
---@param windows integer[]
---@return integer[]
local function windows_showing(buffer, windows)
  ---@type integer[]
  local showing = {}
  for _, window in ipairs(windows) do
    if vim.api.nvim_win_get_buf(window) == buffer then
      showing[#showing + 1] = window
    end
  end
  return showing
end

--- Whether `window` is the last window of the editor, which
--- `nvim_win_close()` cannot close (`:help E444`): the only tab page holds no
--- other window but floating ones, which do not count (`relative` is empty
--- for a window that is not floating, `:help nvim_win_get_config()`).
---@param window integer
---@return boolean
local function is_the_last_window(window)
  if #vim.api.nvim_list_tabpages() > 1 then
    return false
  end
  for _, other in ipairs(vim.api.nvim_tabpage_list_wins(vim.api.nvim_win_get_tabpage(window))) do
    if other ~= window and vim.api.nvim_win_get_config(other).relative == "" then
      return false
    end
  end
  return true
end

--- Closes `preview`, the record preview of the file whose buffer is
--- `source_buffer`, unless the file stays shown once `leaving` of the windows
--- showing it have gone: 0 once the file has left its last window, 1 before
--- a window showing it is quit. The event's arguments do not name the window
--- being quit on every Neovim version, but it is sent for the buffer of that
--- window (`:help QuitPre`), so a file shown in one window only is being
--- quit from that window. Also left alone when it is no longer the file's
--- preview, the preview's window was closed or shows another buffer by now,
--- or it is the last window, which cannot be closed, as when the file is
--- quit from a floating window (`:help E444`).
---@param source_buffer integer
---@param preview JsonlRecordPreview
---@param leaving integer how many of the windows showing the file are about to go
local function close_unless_the_file_stays_shown(source_buffer, preview, leaving)
  if
    preview_of_source[source_buffer] ~= preview
    -- In a window of any tab page (`:help nvim_list_wins()`).
    or #windows_showing(source_buffer, vim.api.nvim_list_wins()) > leaving
    or not is_still_shown(preview)
    or is_the_last_window(preview.window)
  then
    return
  end
  close(source_buffer)
end

--- Closes `preview`, the record preview of the file whose buffer is
--- `source_buffer`, now that that buffer was wiped out, unless it is no longer
--- the file's preview. Whether the buffer number is still valid says
--- nothing: a buffer reused for another file keeps it (`:help buffer-reuse`).
--- A preview whose window was closed or shows another buffer by now is only
--- forgotten, so that window is left alone. When the preview's window is
--- the last one, which cannot be closed (`:help E444`), its buffer is wiped
--- instead, and Neovim shows another buffer in that window, or an empty one
--- (`:help :bdelete`), as it does for the file's own window.
---@param source_buffer integer
---@param preview JsonlRecordPreview
local function close_with_the_wiped_file(source_buffer, preview)
  if preview_of_source[source_buffer] ~= preview then
    return
  end
  if not is_still_shown(preview) then
    forget(source_buffer)
  elseif is_the_last_window(preview.window) then
    vim.api.nvim_buf_delete(forget(source_buffer).buffer, { force = true })
  else
    close(source_buffer)
  end
end

--- The window of the current tab page that shows the file whose buffer is
--- `source_buffer`, to give focus to: the window focus last came from
--- (`:help CTRL-W_p`, `:help winnr()`) when it shows the file, so that of two
--- windows on the file the one the reader left is the one they return to;
--- otherwise the first that shows it; nil when none does.
---@param source_buffer integer
---@return integer?
local function file_window_to_return_to(source_buffer)
  local previous = vim.fn.win_getid(vim.fn.winnr("#"))
  if previous ~= 0 and vim.api.nvim_win_get_buf(previous) == source_buffer then
    return previous
  end
  return windows_showing(source_buffer, vim.api.nvim_tabpage_list_wins(0))[1]
end

--- Closes `preview`, the record preview of the file whose buffer is
--- `source_buffer`, from a key pressed in the preview's window, and leaves
--- focus in the file's window. Closing the current window gives focus to
--- whichever window takes its space, which can be one below the preview
--- (`:help nvim_win_close()` names no window, `:help 'equalalways'`), so
--- focus moves to the file's window first and the preview then closes from
--- outside, as `<leader>jr` closes it from the file. A preview's buffer that
--- a window split off it kept after that preview closed is no longer its
--- file's preview: its key closes nothing, never the file's newer preview.
---@param source_buffer integer
---@param preview JsonlRecordPreview
local function close_from_its_window(source_buffer, preview)
  if preview_of_source[source_buffer] ~= preview then
    return
  end
  local file_window = file_window_to_return_to(source_buffer)
  if file_window then
    vim.api.nvim_set_current_win(file_window)
  end
  close(source_buffer)
end

--- Shows the record last started showing in `preview`, the record preview of
--- the file whose buffer is `source_buffer`, in its other form, from a key
--- pressed in the preview's window, where focus stays. The record source is
--- not asked: its questions are valid only while the current window shows its
--- buffer (`JsonlRecordSource`), so the record is the one the preview holds,
--- with the text, number and count the source last gave. A preview's buffer
--- that a window split off it kept after that preview closed is no longer its
--- file's preview, and a preview that has started showing no record has no
--- form to change: the key changes nothing in either.
---@param source_buffer integer
---@param preview JsonlRecordPreview
local function change_form_from_its_window(source_buffer, preview)
  local shown = preview.shown_record
  if preview_of_source[source_buffer] ~= preview or not shown then
    return
  end
  start_showing_record(source_buffer, preview, shown, not preview.is_shown_record_wanted_in_full)
end

--- Forgets `preview`, the record preview of the file whose buffer is
--- `source_buffer`, now that it was closed by hand and its buffer wiped out,
--- unless it is no longer the file's preview: a newer preview opened
--- meanwhile has an augroup of the same name, which `forget` would delete
--- (`:help nvim_create_augroup()` reuses a group of that name).
---@param source_buffer integer
---@param preview JsonlRecordPreview
local function forget_once_closed_by_hand(source_buffer, preview)
  if preview_of_source[source_buffer] ~= preview then
    return
  end
  forget(source_buffer)
end

--- Opens the record preview in a split to the right of the current window and
--- shows in it the record under the cursor of `source`, in full form when
--- `is_wanted_in_full` and trimmed otherwise, then the record the cursor moves
--- to, trimmed. Focus stays in the current window, so the next key still
--- moves through the source's records. Called with no preview shown; a
--- preview closed by hand and not yet forgotten is forgotten first: keys
--- typed ahead, from a mapping or a macro, reach this before the deferred
--- forget runs (`:help vim.schedule()`).
---@param source JsonlRecordSource
---@param is_wanted_in_full boolean
local function open(source, is_wanted_in_full)
  if preview_of_source[source.buffer] then
    forget(source.buffer)
  end
  -- Not listed, and a scratch buffer: 'buftype' "nofile" and no swap file, so
  -- it is never modified and `:w` refuses it (`:help nvim_create_buf()`,
  -- `:help scratch-buffer`, `:help 'buftype'`). A scratch buffer "is kept
  -- when closing the window", so 'bufhidden' "wipe" wipes it once it leaves
  -- its window (`:help 'bufhidden'`), and opening and closing previews leaves
  -- no buffers behind. Not 'modifiable', so the reader cannot change it
  -- (`:help 'modifiable'`).
  local buffer = vim.api.nvim_create_buf(false, true)
  vim.bo[buffer].bufhidden = "wipe"
  vim.bo[buffer].modifiable = false
  -- Named after the file, `<file> [record]`, as the rendered markdown view
  -- names its buffer `<file> [render]`, so that the statusline, the window
  -- label and a buffer picker say whose record it is
  -- (`:help scratch-buffer`). The file's full name, so that two files of one
  -- name in two directories give two names (`:help E95`). Set through the
  -- API, never `:file`, which leaves an unlisted buffer holding the old name
  -- (`:help :file_f`), and once 'buftype' is already "nofile": the name is
  -- then not handled like a file name and nothing is written under it
  -- (`:help 'buftype'`), and the `BufFilePost` handlers of other plugins
  -- leave the buffer alone. A name another buffer holds, such as a previous
  -- preview's buffer kept by a window the reader split off it, raises E95,
  -- and leaves this one unnamed but the preview opening; so does a file with
  -- no name.
  local file_name = vim.api.nvim_buf_get_name(source.buffer)
  if file_name ~= "" then
    pcall(vim.api.nvim_buf_set_name, buffer, file_name .. " [record]")
  end
  -- A filetype of its own, not `json` or `jsonl`, so that nothing this config
  -- keys on those attaches to a read-only panel: no language server, linter,
  -- formatter or parser, and not the JSONL filetype plugin
  -- (docs/adr/0002). A dash, since a dot would make it `jsonl` as well
  -- (`:help 'filetype'`), and an underscore would have a plugin named
  -- `jsonl_record` load for every JSONL file (`:help ftplugin-name`). Set
  -- once 'buftype' is already "nofile", so that what attaches on `FileType`
  -- never sees an ordinary buffer, and `vim.lsp.enable()` leaves it alone
  -- (`:help lsp-activate`); and while the buffer is in no window, so that a
  -- `FileType` handler's window options never reach the preview's window.
  vim.bo[buffer].filetype = "jsonl-record"
  -- `split = "right"`, not `vertical = true`, whose side follows 'splitright'
  -- (`:help nvim_open_win()`). Made on the file's buffer, then given the
  -- preview's, so that no fold expression is evaluated, not once: a buffer
  -- new to a window takes the window's global values, which a split copies
  -- from the file's window (`:help local-options`), and from a window whose
  -- global 'foldmethod' is "expr" the preview's buffer would have its fold
  -- levels computed by that window's 'foldexpr' on entering, before the
  -- preview's own 'foldmethod' below is written. A treesitter fold
  -- expression, which a markdown buffer leaves in the window, adds
  -- autocommands to the buffer it is evaluated in. While the window enters
  -- the preview's buffer its global 'foldmethod' is "manual", which computes
  -- nothing (`:help fold-manual`); then it is the file window's again, for a
  -- window split off the preview onto another buffer. Entering it fires
  -- `BufLeave` and `BufEnter` (`:help nvim_win_set_buf()`), before the
  -- preview has autocommands of its own. The window is not scroll-bound
  -- first: split off a file in diff mode it folds by diff and is
  -- scroll-bound, and a write of 'foldmethod' there would close and open the
  -- folds of every diff window to its fold level (`:help fold-diff`), undoing
  -- what the reader opened or closed by hand; the buffer it then shows takes
  -- the global value anyway (`:help 'scrollbind'`).
  local window = vim.api.nvim_open_win(0, false, { split = "right", win = 0 })
  vim.wo[window][0].scrollbind = false
  local file_foldmethod =
    vim.api.nvim_get_option_value("foldmethod", { win = window, scope = "global" })
  vim.api.nvim_set_option_value("foldmethod", "manual", { win = window, scope = "global" })
  vim.api.nvim_win_set_buf(window, buffer)
  vim.api.nvim_set_option_value("foldmethod", file_foldmethod, { win = window, scope = "global" })
  -- Its buffer has the global values of the file's window, as said above:
  -- the editor's 'nowrap', 'number',
  -- 'relativenumber' and 'signcolumn', and a 'foldcolumn' a markdown buffer
  -- can leave in that window. So the preview sets its own: long lines wrap,
  -- at a blank ('linebreak'), and each screen row a line continues on keeps
  -- that line's indent ('breakindent'); no line numbers, no sign column
  -- ("no", not "auto", which shows one once a sign is placed,
  -- `:help 'signcolumn'`) and no fold column, so the record's text starts in
  -- the window's first column. Local values only, like `:setlocal`
  -- (`:help vim.wo`): a plain write would also be the window's global value,
  -- which a window split off the preview onto another buffer takes.
  local window_options = vim.wo[window][0]
  window_options.wrap = true
  window_options.linebreak = true
  window_options.breakindent = true
  window_options.number = false
  window_options.relativenumber = false
  window_options.signcolumn = "no"
  window_options.foldcolumn = "0"
  -- Folds by indentation, which Neovim computes from the lines themselves: no
  -- fold expression and no parser. A line's fold level is its indent divided
  -- by the buffer's 'shiftwidth' (`:help fold-indent`), so the preview's
  -- buffer carries the formatter's two-space unit whatever the editor's
  -- value is (8 by default, 2 in this config), and every object and array
  -- is a fold as deep as it is nested. Nothing is closed when a record
  -- appears: the fold level is one at which every fold is open, where the
  -- inherited 0 closes every fold (`:help 'foldlevel'`). Folding
  -- is enabled too: from a window whose global 'foldenable' is off the
  -- preview would show no fold levels, every line at 0, until a key that
  -- closes a fold switched it on (`:help 'foldenable'`).
  -- The buffer's 'shiftwidth' is written after the filetype, so that no
  -- `FileType` handler's value replaces it.
  -- A closed fold is drawn as `M.fold_text()`; Neovim fills the rest of its
  -- row with 'fillchars' `fold`, all of it in `Folded` (`:help fold-foldtext`).
  window_options.foldmethod = "indent"
  window_options.foldlevel = FOLD_LEVEL_WITH_EVERY_FOLD_OPEN
  window_options.foldenable = true
  window_options.foldtext = "v:lua.require'andrew.jsonl.record_preview'.fold_text()"
  vim.bo[buffer].shiftwidth = 2
  local augroup_name = "jsonl-record-preview-" .. source.buffer
  ---@type JsonlRecordPreview
  local preview = {
    window = window,
    buffer = buffer,
    augroup = vim.api.nvim_create_augroup(augroup_name, { clear = true }),
    latest_serial = 0,
    is_shown_record_wanted_in_full = false,
  }
  -- Known before the record is asked for, so a preview that shows no record
  -- can still be closed.
  preview_of_source[source.buffer] = preview

  -- `CursorMovedI` too, for a move in Insert mode (`:help CursorMovedI`).
  -- Entering the file's window or buffer catches a cursor moved while
  -- another window had focus.
  vim.api.nvim_create_autocmd({ "CursorMoved", "CursorMovedI", "BufEnter", "WinEnter" }, {
    group = preview.augroup,
    buffer = source.buffer,
    desc = "Record preview: follow the cursor to another record",
    callback = function()
      show_record_at_cursor(source, preview, false)
    end,
  })
  -- An edit fires `CursorMoved` too (`:help CursorMoved`), but the cursor
  -- stays on the record shown, which the follow above skips. `TextChangedP`
  -- as well, since `TextChangedI` is not sent while the popup menu is visible
  -- (`:help TextChangedI`).
  vim.api.nvim_create_autocmd({ "TextChanged", "TextChangedI", "TextChangedP" }, {
    group = preview.augroup,
    buffer = source.buffer,
    desc = "Record preview: show the record under the cursor as edited",
    callback = function()
      show_edited_record_at_cursor(source, preview)
    end,
  })
  -- Sent once the file leaves its last window, not while another window
  -- still shows it (`:help BufWinLeave`), for another file opened in its
  -- window as for the window closed. It arrives while that window or buffer
  -- is being torn down, where closing another window can abort the reader's
  -- own command (E855 when only the preview would be left), so the close is
  -- deferred until it has finished (`:help vim.schedule()`, `:help textlock`).
  vim.api.nvim_create_autocmd("BufWinLeave", {
    group = preview.augroup,
    buffer = source.buffer,
    desc = "Record preview: close with the file once it leaves its last window",
    callback = function()
      vim.schedule(function()
        close_unless_the_file_stays_shown(source.buffer, preview, 0)
      end)
    end,
  })
  -- Sent before the file's buffer is wiped out, while it is being torn down
  -- as on `BufUnload`, when buffers and windows are not to be switched
  -- (`:help BufWipeout`, `:help BufUnload`, `:help textlock`), so
  -- the close is deferred like the one above. Also sent for a buffer with no
  -- name and no text reused for another file, which leaves no window and
  -- sends no `BufWinLeave` (`:help buffer-reuse`); and for a file only
  -- hidden, or whose window the wipe closed when that leaves the preview as
  -- the last window, where the close above does nothing.
  vim.api.nvim_create_autocmd("BufWipeout", {
    group = preview.augroup,
    buffer = source.buffer,
    desc = "Record preview: close with the file once its buffer is wiped out",
    callback = function()
      vim.schedule(function()
        close_with_the_wiped_file(source.buffer, preview)
      end)
    end,
  })
  -- Sent for `:quit`, `:wq`, `:x`, `ZZ`, `CTRL-W q` and `:qall`, for the
  -- buffer of the window being quit, before Neovim decides whether that quit
  -- closes the window or exits (`:help QuitPre`). The preview is neither a
  -- help nor a preview window (`:help 'previewwindow'` belongs to `:pedit`),
  -- so it counts as an edit window, and quitting the file's last window
  -- would only close that window and leave the preview open as the last
  -- one (`:help edit-window`). `ExitPre` comes too late: it is sent only
  -- once the quit already exits (`:help ExitPre`). `:close` and `CTRL-W c`
  -- are not among the commands that send it (`:help QuitPre`, `:help :close`),
  -- so they still leave the preview. The close runs at once, unlike the
  -- closes above: nothing is torn down yet, and the quit is decided right
  -- after.
  vim.api.nvim_create_autocmd("QuitPre", {
    group = preview.augroup,
    buffer = source.buffer,
    desc = "Record preview: close before the file's last window is quit",
    callback = function()
      close_unless_the_file_stays_shown(source.buffer, preview, 1)
    end,
  })
  -- `q` and `<leader>jr`, the key that toggles the preview in the file, close
  -- the preview from inside its window through `close_from_its_window`, never
  -- `M.toggle`, which could leave focus in a window below the preview.
  -- Mapped in the preview's buffer only, so that `q` in the file still
  -- starts recording a macro (`:help :map-local`, `:help q`), and gone with
  -- the buffer once it is wiped. `q` is `nowait`, so that a global mapping
  -- starting with `q` never makes it wait for another key
  -- (`:help :map-nowait`). `<leader>jR`, the key that toggles the record
  -- under the cursor in full in the file, changes the form of the record the
  -- preview shows through `change_form_from_its_window`, never
  -- `M.toggle_full`, whose record source cannot be asked from this window.
  -- Unmapped here it would be read as other keys, `R` among them, Replace
  -- mode in a buffer that is not modifiable (`:help E21`). `<leader>jr` and
  -- `<leader>jR` are bound by the entry module, so each has the description
  -- it has in the file; the entry module is required here, never this module
  -- by it at load time.
  local function close_from_inside()
    close_from_its_window(source.buffer, preview)
  end
  vim.keymap.set(
    "n",
    "q",
    close_from_inside,
    { buffer = buffer, silent = true, nowait = true, desc = "JSONL: close the record preview" }
  )
  local jsonl = require("andrew.jsonl")
  jsonl.bind_record_preview_key(buffer, close_from_inside)
  jsonl.bind_full_record_key(buffer, function()
    change_form_from_its_window(source.buffer, preview)
  end)

  -- Every ordinary close of the preview, `:close` or `CTRL-W c` in its
  -- window, `:only` or `:hide`, wipes its buffer, as 'bufhidden' "wipe"
  -- does (`:help 'bufhidden'`), and so does wiping it out by hand. Sent while
  -- the buffer is being torn down, when buffers and windows are not to be
  -- switched (`:help BufWipeout`, `:help textlock`), so the forget is
  -- deferred like the closes above (`:help vim.schedule()`). The buffer is
  -- no longer coloured at once, since writing a table is none of what
  -- textlock forbids: a buffer with no name and no text reused for another
  -- file keeps its number and is sent this first (`:help buffer-reuse`), and
  -- would be coloured as a preview until the forget. The closes of this
  -- module forget the preview before its buffer is wiped, which deletes this
  -- autocommand first.
  vim.api.nvim_create_autocmd("BufWipeout", {
    group = preview.augroup,
    buffer = buffer,
    desc = "Record preview: forget it once it is closed by hand",
    callback = function()
      is_showing_formatted_json[buffer] = nil
      vim.schedule(function()
        forget_once_closed_by_hand(source.buffer, preview)
      end)
    end,
  })

  show_record_at_cursor(source, preview, is_wanted_in_full)
end

--- Closes the record preview of `source`'s file when it is open and its
--- window still shows it; otherwise opens it on the record under the cursor
--- of `source`, also when a preview closed by hand is not yet forgotten.
--- Called from a window showing the source's buffer, as the key of that
--- buffer is: the preview opens to the right of the current window
--- (`:help nvim_open_win()`, `win` 0), so beside the source's buffer.
---@param source JsonlRecordSource
function M.toggle(source)
  local preview = preview_of_source[source.buffer]
  if preview and is_still_shown(preview) then
    close(source.buffer)
    return
  end
  open(source, false)
end

--- Shows the record under the cursor of `source` in full form, formatted
--- with no limits, in the record preview of `source`'s file. With no preview
--- shown, also when a preview closed by hand is not yet forgotten, it opens
--- one as `toggle` does, whose first and only formatting request is the full
--- form, so the trimmed form is never shown on the way. When the record
--- under the cursor is the one last started showing and it is wanted in full
--- form, it is shown trimmed again instead, so a second press returns to the
--- trimmed form. The record under the cursor is asked for, not the one
--- shown: they differ while a move has not yet been followed, and then the
--- record under the cursor is shown in full form. With the cursor on no
--- record nothing is fetched. Called from a window showing the source's
--- buffer, as the key of that buffer is: a preview it opens is put to the
--- right of the current window, as `toggle`'s is, so beside the source's
--- buffer.
---@param source JsonlRecordSource
function M.toggle_full(source)
  local preview = preview_of_source[source.buffer]
  if not preview or not is_still_shown(preview) then
    open(source, true)
    return
  end
  local record_number = source.record_number_at_cursor()
  if not record_number then
    return
  end
  start_showing_record(
    source.buffer,
    preview,
    source.record(record_number),
    not is_shown_in_full(preview, record_number)
  )
end

return M
