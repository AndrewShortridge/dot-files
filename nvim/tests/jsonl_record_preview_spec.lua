-- Spec for andrew.jsonl.record_preview: one record of a JSONL file, formatted,
-- beside the file.
--
-- WHAT THIS IS GUARDING
--
-- 1. In a JSONL buffer, `<leader>jr` adds exactly one window, directly to the
--    right of the file's window, and once the result arrives that window's
--    buffer holds exactly the lines the formatter gives the record under the
--    cursor with its default limits. The record's text is formatted, never
--    decoded and encoded again: its keys keep their order and its numbers are
--    as written.
-- 2. Focus stays in the file: after `<leader>jr` the current window is the
--    file's window and the current buffer its JSONL buffer, the cursor is on
--    the same record and column, and the editor is in Normal mode, both right
--    after the key and once the preview shows the record; a motion typed
--    directly after the key moves the cursor in the file, not in the preview.
-- 3. `<leader>jr` toggles: pressed in the file while its preview is open, it
--    closes the preview. The layout is again the one from before it opened,
--    focus is in the file's window with the cursor on the same record and
--    column, in Normal mode, and no error is reported. After that, moving to
--    another record opens no window and reports no error, and the next press
--    opens a preview of the record the cursor is on then, not of the one shown
--    before. The key's description says it toggles.
-- 4. A record is shown trimmed. An array with more items than the
--    formatter's default limit shows that many items and then the marker line
--    `… N more items`; a string with more characters than its default limit
--    shows that many, and the marker `… N more characters` on the same line;
--    a record with nothing longer than the limits is shown whole, with no
--    marker. In each case the preview's lines are exactly the formatter's
--    with its default limits. The limits are read from the formatter, never
--    repeated in the preview: an unedited copy of the record preview beside a
--    formatter whose default limits differ shows the record trimmed to those.
-- 5. A record of any size is formatted off the main thread. On a record of
--    several megabytes `<leader>jr` returns with the preview's window open
--    and the record not yet in it, and the record's lines arrive while the
--    case waits; a motion made in the file while that record is being
--    formatted has moved the cursor before the preview shows the record. A
--    small record takes the same path: it is not in the preview when the key
--    returns either. While the preview opens on either, the main thread calls
--    neither the JSON decoder nor the formatter's `format`.
-- 6. While the preview is open it shows the record the cursor is on. A move
--    to another record (`j`/`k`, `G`, `gg`, a search, or a move in Insert
--    mode) makes the preview show that record's formatted lines, in the same
--    window, and moving back shows the first record again. No window is
--    added or closed and focus stays in the file. Coming back to the file's
--    window after its cursor was moved while the preview had focus shows the
--    record under the cursor too.
-- 7. After a fast run of moves only the record the cursor ended on is shown.
--    Each move to another record starts a request, and a result that is not
--    the latest request's changes nothing, whatever order the results arrive
--    in. Moving through 30 records without waiting, the preview shows the
--    last one once every request has returned, and its buffer was written
--    once. Passing over a record of several megabytes onto a small one, the
--    small one's result arrives first and is shown; the large one's, arriving
--    afterwards, leaves the preview's lines and change count as they were.
--    Each case waits until every request it started has returned, and until
--    what those results scheduled has run, before its final assertion.
-- 8. Every record is shown from its top. With the preview scrolled to the end
--    of a record longer than its window, a move to another record leaves the
--    preview's window showing that record from its first line, with the
--    preview's cursor on it. Going on to a record shorter than the old scroll
--    position reports no error, and focus stays in the file.
-- 9. An edit to the record shows in the preview, saved or not. With the
--    preview open, a change made in Normal mode to the record under the
--    cursor makes the preview show the changed record's formatted lines, and
--    undoing it shows the record as it was; text typed into the record in
--    Insert mode is shown while still in Insert mode. The file on disk keeps
--    its records throughout and the file's buffer is modified after the
--    edit; no window is added or closed, focus stays in the file with the
--    cursor where the edit left it, and no error is reported.
-- 10. A record that is not valid JSON shows the decoder's message. With the
--     cursor on a record the built-in decoder rejects (cut short, a value
--     followed by more text, two values), the preview's body is exactly one
--     line, the decoder's message for that text, never the record handed to
--     the formatter; each such record shows its own message. Nothing is
--     raised and nothing is printed: the last error message and the message
--     history stay empty. A valid record of the same file, opened on or
--     moved to, is shown formatted.
-- 11. A blank record is shown as an empty line, with no request made. With
--     the cursor on an empty record, at the very end of the file or between
--     two records, or on a record of only spaces and tabs, the preview's
--     body is exactly one empty line, never a decoder's message, and no
--     worker request is started for it, both when `<leader>jr` opens on the
--     empty record that ends the file and when the cursor moves onto a blank
--     record from a record shown formatted. The result of a request started
--     for the record before it, arriving afterwards, leaves the preview's
--     lines and change count as they were. Nothing is raised and nothing is
--     printed, also once the preview's buffer has been wiped out.
-- 12. The title names the record and the count. The preview's window has a
--     winbar, its title, which begins `record N of M`: the record's number
--     and the file's record count as the record source gives them with the
--     record, for a raw JSONL buffer its line number and its number of
--     lines, blank records included. On the second and third of three
--     records it is `record 2 of 3` and `record 3 of 3`; the file's window
--     has no winbar. The title is written together with the body it
--     describes: until the first result arrives the preview shows neither,
--     and after a move it still names the record shown until the next
--     record's lines arrive.
-- 13. The title gives the record's size in readable units. After the record
--     and the count, separated by ` · `, the title gives the size of the
--     record's text in bytes: below 1,024 bytes in bytes (`100 B`,
--     `1023 B`), then in whole kilobytes rounded to the nearest (`1 KB` for
--     1,024 bytes, `3 KB` for 3,000 and for 3,500), and from 1,024 KB in
--     megabytes with one decimal (`3.9 MB`). It counts bytes, not
--     characters, and is the record's size, not the preview's: a record of
--     about 3.9 MB trimmed to three lines reports its full size.
-- 14. The title says in how many places the record was trimmed. A record the
--     formatter trimmed ends its title, after the size, in
--     `· trimmed in N places`, or `· trimmed in 1 place` for one, where N is
--     the count the formatter returned for that request in the worker
--     thread, never a count of the markers shown: the main thread neither
--     decodes nor formats the record, and a formatter that reports another
--     count is believed. A record with nothing longer than the limits has no
--     such part, also after a move from a trimmed one.
-- 15. The title of a record that is not valid JSON ends in
--     `· not valid JSON`. With the decoder's message as the body, the title
--     is the record's number, the count and its size, then that ending,
--     with no trimmed part, even for a text the formatter would trim and
--     after a move from a trimmed record. A valid record's title has no such
--     part. The ending comes and goes with the body: opened on such a
--     record, on a move onto it or away from it, and after an edit that
--     makes a record invalid and its undo; right after a move, title and
--     body both still describe the record shown.
-- 16. The title of a blank record ends in `· empty line`. With one empty
--     line as the body, for an empty record at the end of the file or
--     between two records and for a record of only spaces and tabs, the
--     title is the record's number, the count and its size (`0 B`, or the
--     bytes of its spaces and tabs), then that ending, with no trimmed part
--     and no `· not valid JSON`, opened on it and after a move onto it from
--     a formatted, an invalid or a trimmed record. The title of a record
--     that is not blank has no such ending, also after a move away from a
--     blank one.
-- 17. A formatter failure is reported as a failure, never as not valid JSON.
--     Beside an unedited copy of the record preview, a formatter that raises
--     in the worker thread, or a formatter file that is missing or does not
--     compile there, makes the preview's body the error raised, one line per
--     line of it, under a title of the record's number, the count and its
--     size, then `· formatting failed`, with no trimmed part and never
--     `· not valid JSON`, also after a move from a record that is not valid
--     JSON, which that formatter still leaves reported as not valid JSON.
--     Nothing is raised or printed on the main thread, and `<leader>jr`
--     still closes the preview. With the real formatter a record that is not
--     valid JSON is reported as such (points 10 and 15).
-- 18. Long values wrap in the preview although the file does not wrap.
--     With the editor's 'wrap' off, as this config sets it, the preview's
--     window wraps long lines: a record holding a string much wider than
--     the window takes more screen rows than the preview has lines, and
--     every character of every line is on screen inside the window's
--     columns. No word is broken across two screen rows, and each screen row
--     a long line continues on starts at that line's indent. That the
--     file's window still does not wrap is point 31. The values are the
--     preview's window's own: a window split off the preview's window, or
--     off the file's, onto another buffer has the editor's usual 'wrap',
--     'linebreak' and 'breakindent' (all off).
-- 19. The preview has no line numbers and no sign column. With the file's
--     window showing line numbers, relative line numbers, a sign column and
--     a fold column as its global values, as this config sets them, the
--     preview's window has 'nonumber', 'norelativenumber', 'signcolumn'
--     "no" and 'foldcolumn' "0", and the record's first character in the
--     window's first column. The file's window keeps all four, and as many
--     columns in front of its text. The values are the preview's window's
--     own: a window split off the preview's window, or off the file's, onto
--     another buffer has the file's window's values.
-- 20. The preview's buffer belongs to the preview alone. While the preview
--     is open it is not in the buffer list, has 'buftype' "nofile" and no
--     swap file, and is never marked modified, also after another record is
--     written into it; `:w` in it is refused with E382. It is not
--     modifiable: `x`, `dd` and typed text in the preview's window are
--     refused with E21 and leave its lines as they were, while the preview
--     still writes each record's lines into it. Once `<leader>jr` closes the
--     preview its buffer no longer exists, and opening and closing the
--     preview ten times leaves as many buffers, listed or not, as there were
--     before.
-- 21. The preview's buffer is named after the file. The preview of
--     `events.jsonl` has a buffer named `events.jsonl [record]`: the file's
--     own name followed by ` [record]`, and that is what a statusline's `%t`
--     shows of it. The name is only a label: with the preview open, after
--     another record is written into it and `:wall`, no file of that name is
--     in the file's directory or in the working directory. A name another
--     buffer already holds does not stop the preview: it opens beside the
--     file and shows the record under its title, and the other buffer keeps
--     its name and lines. A JSONL buffer with no file name gets a preview all
--     the same, beside it, showing the record under its cursor.
-- 22. The preview has its own filetype and nothing attaches to it. Its
--     buffer's filetype is `jsonl-record`. The JSONL filetype plugin does
--     not run for it: the entry module attaches to the file's buffer when
--     the file opens and to no buffer when the preview opens. No language
--     server client attaches to it, neither one started on the filetype
--     event of `json`, `jsonc` and `jsonl` nor one enabled for every file,
--     while both attach to the file's buffer. No treesitter highlighter is
--     active on it and no parser can be made for it, while the file's
--     buffer, its filetype given a parser, is highlighted.
-- 23. `q` in the preview closes it. With focus moved into the preview's
--     window, `q` closes the preview, also with another window below it:
--     focus is then in the file's window, on the same record and column, in
--     Normal mode, whether the preview was entered from the file's window or
--     from that other window, and nothing is raised or printed. `q` is
--     mapped in the preview's buffer only, with the description
--     `JSONL: close the record preview`; in the JSONL buffer it is not mapped
--     and starts recording a macro. After a close with `q`, `<leader>jr` in
--     the file opens a preview again, beside the file, showing the record
--     under the cursor.
-- 24. The preview closes when the file leaves its last window. Another file
--     opened in the file's window, or the file's window closed with another
--     ordinary window open, closes the preview once the window or buffer
--     being torn down has finished, and the other windows stay; the cases
--     wait for the preview's window to be gone, never for a fixed time.
--     With the file in two windows, closing or replacing one keeps the
--     preview, and the second going, closed or replaced, closes it. Nothing
--     is raised or printed. Showing the file again, `<leader>jr` opens a
--     preview as on a fresh file: beside it, on the record under the cursor,
--     under its title, its buffer named after the file, focus left in the
--     file.
-- 25. The preview closes when the file's buffer is wiped out. Wiping it out
--     while it is in a window, with only the file and the preview open or
--     with another ordinary window open, closes the preview's window once
--     the buffer being torn down has finished, and its buffer is gone; so
--     does Neovim reusing a JSONL buffer with no name and no text for
--     another file. When the wipe leaves the preview's window as the last
--     one, from the file's window with another buffer listed or from the
--     preview's window, the preview's buffer is wiped instead and that
--     window shows another buffer, with no title. The cases wait for the
--     preview's window to be gone, or, for the last window, its buffer,
--     never for a fixed time. Nothing is raised or printed. Afterwards
--     `<leader>jr` opens a preview as on a fresh file, on another JSONL file
--     and on the same file opened again.
-- 26. `:q` on the file's last window quits Neovim. In a child Neovim
--     holding only a JSONL file and its preview, `:q` in the file's window
--     ends the process with exit code 0, as `:qa` with the preview open
--     does, and no error is reported on its error output. With the file in
--     two windows `:q` in one closes that window only and the preview
--     stays; with another ordinary window open `:q` in the file's window
--     closes that window; Neovim stays open both times and nothing is
--     raised. The child's exit is waited for at most a limit, so a Neovim
--     kept open is reported as a failure, never as a hang.
-- 27. A preview closed by hand can be reopened with `<leader>jr`. Closed
--     with `:close` or `<C-w>c` in its window, with `:only` in the file's
--     window, or by wiping its buffer out, the preview is forgotten: the
--     close prints no error, and a move to another record afterwards opens
--     no window, starts no worker request, leaves the file's lines and the
--     buffers as they were, and raises and prints nothing. The first
--     `<leader>jr` in the file then opens a preview as on a fresh file,
--     never spent on closing the one already gone, both once the close's
--     teardown has finished and typed before it has; that preview follows
--     the cursor to another record.
-- 28. A result arriving after the preview closed changes nothing. Closed
--     with `<leader>jr` in the file or by wiping its buffer out while a
--     record of several megabytes is being formatted, the preview stays
--     closed once that request has returned: no window appears, no buffer
--     is created, focus stays in the file, and nothing is raised or
--     printed. Closed that way, then opened again on another record before
--     the old request has returned, the new preview shows that record, and
--     its lines, change count and title are unchanged once the old request
--     has returned. Each case asserts that the old request had not returned
--     when the preview closed or opened again, and waits until it has
--     returned, and what it scheduled has run, before its final assertions.
-- 29. Quitting while a record is being formatted exits cleanly. In a
--     child Neovim holding only a JSONL file and its preview, `:q` or `:qa`
--     typed in the file's window while a record of several megabytes is
--     being formatted ends the process with exit code 0, not by a signal
--     as a crash would, and nothing on its error output but the command
--     typed, within `RESULT_LIMIT_MS` of the keys, the time every case
--     allows one result to arrive: the exit may wait for that request,
--     which cannot be cancelled, and for nothing more. Typed with the
--     record shown and no request running, the same quit ends it at once,
--     within half a second. The child reports the worker requests it had
--     started, and of those returned, when it typed the keys: one started
--     each time, and none returned while the record was being formatted,
--     so the exit had that request to wait for. The exit is waited for at
--     most its limit, so a Neovim kept running is reported as a failure,
--     never as a hang.
-- 30. `<leader>jr` exists only in JSONL buffers. In a JSONL buffer it is
--     mapped in Normal mode, local to the buffer, with its description, and
--     no mapping beginning with `<leader>j` is global, also once the record
--     preview has been opened and closed. In a text file and a JSON file
--     opened afterwards it is not mapped, nor in the JSONL buffer once its
--     filetype is changed to another. A second JSONL file and a buffer whose
--     filetype is set to `jsonl` by hand get it, the first JSONL buffer
--     keeps it, and setting a JSONL buffer's filetype again leaves the one
--     mapping, which still opens and closes the preview. Nothing is raised
--     or printed.
-- 31. The raw file keeps one record per row and its JSON colouring. A
--     window showing a JSONL file does not wrap, with the editor's 'wrap'
--     on as well as off: each record takes one screen row, also one wider
--     than the window, which `zl` scrolls sideways, and also with the
--     preview open. That is the window's own value, as `:setlocal` writes
--     it: a text file opened in the file's window, or in a window split off
--     it, wraps as the editor's 'wrap' says, and the JSONL file shown again
--     there does not. The config's treesitter plugin registers the `json`
--     parser for the `jsonl` filetype, which nothing registers before it,
--     and its highlight guard leaves highlighting on for a small JSONL file,
--     one of 20,000 records and one of 1.5 MB on disk, and turns it off for
--     one of a record or a byte more.
-- 32. The preview shows records from any record source. Opened by calling
--     its `toggle` with a record source over a buffer of prose, with another
--     window to the right of that buffer's window, where the source maps
--     each line to a record number of its own (line 3 is record 30), and
--     gives each record's JSON text and a count of 340 from a table, the
--     preview opens directly to the right of the prose buffer's window, the
--     other window kept to its right. Its body is record 30's JSON text
--     formatted, and its title is `record 30 of 340` and that text's size,
--     never `· not valid JSON`: the number, the count and the text come
--     from the source, never from the buffer's lines, line numbers or line
--     count. Nothing is raised or printed.
-- 33. A record source that answers none leaves the preview as it is.
--     Opened by calling its `toggle` with a record source over a buffer of
--     prose that answers none on the lines between its records, with the
--     cursor on such a line, the preview raises nothing, and a move onto a
--     record then shows it. A move from a record onto a line of none, and a
--     move from there back onto the record shown, fetch no record from the
--     source and start no worker request, and leave the preview's lines,
--     their change count and the title as they were, once every request
--     has returned. A move onto another record shows that record. Nothing
--     is raised or printed. What a preview opened on none shows before its
--     first record is not pinned.
-- 34. `<leader>jr` inside the preview closes it. With focus moved into the
--     preview's window, `<leader>jr` closes the preview and opens no window,
--     also with another window below the preview: focus is then in the
--     file's window, on the same record and column, in Normal mode, once
--     the key returns and once every scheduled callback has run. In the
--     preview's buffer it is mapped in Normal mode, local to that buffer,
--     with the description it has in the JSONL buffer, beside `<leader>jR`
--     (point 115), and no mapping beginning with `<leader>j` is global.
--     Afterwards `<leader>jr` in the file opens a preview as on a fresh
--     file. Nothing is raised or printed.
-- 35. Two JSONL files each have their own preview. With two JSONL files
--     side by side, `<leader>jr` in each opens a preview directly to the
--     right of that file, on the record under its cursor, focus left in that
--     file. A move to another record in one changes that file's preview
--     only, starting one request: the other's lines, change count and title
--     are as they were. `<leader>jr` in one closes that file's preview only:
--     the other stays beside its file, as it was, and still follows its
--     file's cursor. Two files of the same name in two directories both have
--     a preview open, beside its file and showing its record, each buffer
--     named after its own file. A result arriving for one file's preview,
--     after the other file's preview has shown its record, is written into
--     its own preview only: the other's lines, change count and title are as
--     they were. Nothing is raised or printed.
-- 36. There is one record preview. In a JSONL buffer `<leader>cp` is not
--     mapped, before or after the preview opens. With no `jq` on `$PATH`,
--     `<leader>jr` opens the preview directly to the right of the file and
--     shows the record under the cursor formatted, under its title. Nothing
--     warns that `jq` is missing and nothing tries to run it: nothing is
--     raised or printed.
-- 37. Keys are drawn in the colourscheme's property colour. With the preview
--     showing `{"name":"second","id":2}`, after a redraw every character of
--     `"name"` and of `"id"`, quotes included, is drawn in the colour
--     `@property` resolves to, through `JsonlRecordKey`, which exists once
--     the record preview is loaded and is a link to `@property`; no other
--     character of the preview is drawn with it, and none is coloured but
--     the value `"second"`, drawn as a string (point 38), and `2`, drawn as
--     a number (point 39): not the colons, the comma, the braces or the
--     indentation. Nothing is raised or printed.
-- 38. String values are drawn in the colourscheme's string colour. After a
--     redraw every character of a member's string value, of each string
--     item of an array and of a record that is one string, quotes included,
--     is drawn in the colour `@string` resolves to, through
--     `JsonlRecordString`, which exists once the record preview is loaded
--     and is a link to `@string`; that holds for strings that read like a
--     number or a literal (`"12"`, `"true"`) and for `""`. Keys stay drawn
--     with `JsonlRecordKey`, and the comma between two items of an array is
--     not coloured. Nothing is raised or printed.
-- 39. Numbers are drawn in the colourscheme's number colour. After a redraw
--     every character of a number as the record writes it, sign, fraction
--     and exponent included (`12`, `-1.5e-3`, a 20-digit integer), of each
--     number item of an array and of a record that is one number is drawn
--     in the colour `@number` resolves to, through `JsonlRecordNumber`,
--     which exists once the record preview is loaded and is a link to
--     `@number`. The comma after a number is not coloured, and keys stay
--     drawn with `JsonlRecordKey`. Nothing is raised or printed.
-- 40. `true`, `false` and `null` are drawn in the colourscheme's boolean
--     colour. After a redraw every character of `true`, `false` and `null`
--     as the value of a member, of each literal item of an array
--     (`[true,null]`) and of a record that is `null` is drawn in the colour
--     `@boolean` resolves to, through `JsonlRecordLiteral`, which exists
--     once the record preview is loaded and is a link to `@boolean`. The
--     comma after a literal is not coloured, and keys stay drawn with
--     `JsonlRecordKey`. Nothing is raised or printed.
-- 41. The marker line of a trimmed array is drawn in a colour of its own.
--     With the preview scrolled to the end of a record holding an array
--     longer than the formatter's default limit, after a redraw every
--     character of its marker line from the `…` to the end of the line,
--     `… 5 more items`, `… 1 more item` or `… 9,980 more items` with its
--     thousands separator, is drawn as one run in the colour
--     `DiagnosticInfo` resolves to, through `JsonlRecordTrimmed`, which
--     exists once the record preview is loaded and is a link to
--     `DiagnosticInfo`; the indentation before the `…` is not coloured, nor
--     the `]` below it, and the items above it stay drawn with
--     `JsonlRecordNumber`. Nothing is raised or printed.
-- 42. The lines of a previewed record have the fold levels their nesting
--     implies. The preview's window folds by indentation, 'foldmethod'
--     `indent` as its local value, its global value the file's window's,
--     with the formatter's two-space indent as the unit: the fourteen lines
--     of `{"a":{"b":1,"c":2},"d":[1,[2,3]],"e":"x"}` have the fold levels
--     0, 1, 2, 2, 1, 1, 2, 2, 3, 3, 2, 1, 1, 0, read in the preview's window
--     while focus stays in the file's and the editor's 'shiftwidth' is 8,
--     as under `-u NONE`. A record of one line, `42`, `"hello"` or `{}`,
--     has level 0 and no fold. That the preview still shows no fold column
--     is point 19. Nothing is raised or printed.
-- 43. Nothing is closed when a record appears. With the file's window's
--     'foldlevel' 0 as its global value, the editor's default, which the
--     preview's window takes, no line of the first record a just-opened
--     preview shows is in a closed fold (`foldclosed()` is -1), for an
--     array nested 25 levels deep, whose deepest lines have fold level 20,
--     the deepest indentation folds reach, opened from a file's window
--     whose global 'foldenable' is off, and for
--     `{"a":{"b":1,"c":2},"d":[1,[2,3]],"e":"x"}`, whose deepest lines have
--     fold level 3, opened from one whose global 'foldenable' is on, the
--     editor's default. The preview's window has 'foldlevel' 20 and
--     'foldenable' on as its local values, its global values the file's
--     window's, either way. Nothing is raised or printed by either record.
-- 44. `za` closes and opens the container the cursor is in. With focus in
--     the preview's window, `za` on the line of `"b"` in
--     `{"a":{"b":1,"c":2},"e":"x"}` closes the lines of `"b"` and `"c"` into
--     one fold (`foldclosed()`), and the lines `"a": {` and `},` stay out of
--     it; `za` again leaves no line in a closed fold; on the line `"a": {`
--     it closes every line between the record's first and last. The items
--     of `[[1,2],[3,4]]` close and open the same way. It is Neovim's own
--     key: no mapping local to the preview's buffer begins with `z`, and
--     `za` is not mapped. The file's window, its cursor, first line on
--     screen, lines, change count, closed folds and fold options, is
--     unchanged, and back in the file the preview still follows the cursor
--     to the next record. Nothing is raised or printed.
-- 45. `zM` closes everything and `zR` opens it. With focus in the
--     preview's window, `zM` on `{"a":{"b":1,"c":2},"d":[1,[2,3]],"e":"x"}`
--     puts every line of a fold level above 0 into the one closed fold of
--     the record's first level (`foldclosed()` 2), its first and last line
--     staying out of it; `zR` then leaves no line in a closed fold. `zM`
--     then `zo` on that fold opens the first level and leaves the
--     containers of `"a"` and `"d"` closed, and `[2,3]` inside the one of
--     `"d"`; `zR` again leaves no line in a closed fold. The file's window,
--     given 'foldlevel' 3 and 'nofoldenable' as its local values so that a
--     key acting there would show, keeps its cursor, first line on screen,
--     lines, change count, closed folds and fold options. Nothing is raised
--     or printed.
-- 46. A cut string and its marker are two colours on one line. On a member
--     whose string value is 5 characters longer than the formatter's
--     default limit, shown as `"text": "`, the characters shown, `",` and
--     `  … 5 more characters` on one line, followed by another member, and
--     on the last member of its object, where no comma precedes the marker,
--     after a redraw the key is drawn with `JsonlRecordKey`; the string
--     with `JsonlRecordString`, seen from its opening quote at the top of
--     the preview and to its closing quote with the preview scrolled to the
--     end of the line; the marker from its `…` to the end of the line as
--     one run with `JsonlRecordTrimmed`; and the comma and the two spaces
--     between them, on screen, with neither. What Neovim draws in `NonText`
--     over a line taller than the window (`@@@`, `<<<`) is not the
--     preview's and is not read. Nothing is raised or printed.
-- 47. Opening the preview from a file in diff mode leaves the folds of the
--     diff windows as the reader left them. Two files of 60 records,
--     differing in record 30, are diffed, the file's window having global
--     'foldmethod' "expr", as this config's markdown filetype plugin leaves
--     it. After `zo` opens the fold over lines 1 to 23 in both scroll-bound
--     windows, `<leader>jr` leaves lines 1 to 36 in no closed fold and
--     lines 37 to 60 in the closed fold starting at 37, in both windows.
--     Nothing is raised or printed.
-- 48. The decoder's message for a record that is not valid JSON is not
--     coloured. With the preview showing the decoder's message for
--     `{"a": 1,`, moved to from a valid record, and for the other records
--     of points 10, 15 and 16 that are not valid JSON (`{"a":1} trailing`,
--     `{"a":1}{"b":2}`, an array the formatter would trim followed by ` x`,
--     and `{"id":1`), each its own message, after a redraw no character of
--     it is drawn in a colour, none with any of the five highlight groups,
--     while its first and last characters are on screen. The valid record
--     of the same file, opened on before them and moved back to after them,
--     is drawn with its keys, number, string and literal in their colours.
--     Nothing is raised or printed.
-- 49. A cut key keeps the key colour beside its marker. On a member whose
--     key is 3 characters longer than the formatter's default limit and
--     whose value is `12`, shown as `"`, the characters shown, `": 12,` and
--     `  … 3 more characters` on one line, followed by another member,
--     after a redraw the key is drawn with `JsonlRecordKey`, seen from its
--     opening quote at the top of the preview and to its closing quote with
--     the preview scrolled to the end of the line; `12` with
--     `JsonlRecordNumber`; the marker from its `…` to the end of the line as
--     one run with `JsonlRecordTrimmed`; and the colon, the space after it,
--     the comma and the two spaces before the marker, on screen, with none
--     of them. On a member whose key and string value are both cut, 3 and 5
--     characters longer than the limit, the line ends in the key's marker,
--     then the value's, each drawn as one run with `JsonlRecordTrimmed`,
--     and the two spaces between them, on screen, are not coloured.
--     `NonText` is not read, as in point 46. Nothing is raised or printed.
-- 50. Punctuation and indentation are never coloured. On a record holding
--     keys, strings, numbers, literals, nested and empty containers and an
--     array 5 items longer than the formatter's default limit, after a
--     redraw at the top of the preview and again scrolled to its end, every
--     line on screen is on it whole and each of its characters is drawn as
--     the formatter's spans for that line say: inside a span with the
--     highlight group of its kind, outside every span with none of the
--     five. Every line of the record is on screen in one of the two views.
--     The lines of only brackets, `{`, `}`, `[`, `],` and `},`, are not
--     coloured; on `  "a": {`, `  "d": [`, `  "e": [],` and `  "o": {}` only
--     the key is; the colon and the space after a key, the comma ending a
--     line and the indentation are not. Nothing is raised or printed.
-- 51. One table holds each kind's group and what it links to. The record
--     preview's `HIGHLIGHT_OF_TOKEN_KIND` has an entry per token kind
--     holding only a `group` and a `link`, no colour. Walking it, each token
--     kind has the group the preview colours it with, and no other kind has
--     an entry; each group exists and is a link to the standard group its
--     entry names, and resolves to the colour this spec gives that standard
--     group.
-- 52. Every token kind the formatter can return has a group. Each name in
--     the formatter's own list of token kinds (`TOKEN_KINDS`) has an entry
--     in the record preview's `HIGHLIGHT_OF_TOKEN_KIND`, and the table has
--     an entry for no name that list does not hold. Both are read, neither
--     is written out, so a kind added to the formatter without a group
--     fails, naming that kind.
-- 53. Recolouring a standard group recolours the preview. Each of the five
--     highlight groups is a link, so after `@property`, `@string`,
--     `@number`, `@boolean` or `DiagnosticInfo` is given another colour
--     with `nvim_set_hl()`, the group linking to it resolves to that colour
--     at once, is still that link, and no highlight group is defined but
--     the one recoloured: the record preview runs nothing. With the preview
--     showing `{"name":"second","id":2}`, one `:redraw` after `@property`
--     is recoloured draws `"name"` and `"id"` in the new colour, the rest as
--     before, and the record is not formatted again: no worker request, and
--     the preview's lines, change count and title are as they were. Nothing
--     is raised or printed.
-- 54. The highlight groups are defined again on every colourscheme change.
--     After what `:colorscheme` does, done by hand (every highlight group
--     cleared with `:highlight clear`, which leaves the five groups empty;
--     the standard groups given the new colourscheme's colours; `ColorScheme`
--     sent), each of the five groups is again a link to its standard group
--     and resolves to the colour the new colourscheme gives it. With the
--     preview open across the change, scrolled to the end of a record
--     holding keys, strings, numbers, a literal and a trimmed array, the
--     next `:redraw` draws them and the trim marker in the new colours, no
--     cursor moved, and the record is not formatted again: no worker
--     request, its lines, change count and title as they were. A second
--     change, back to the spec's colours, leaves the groups defined and the
--     preview drawn in them. Nothing is raised or printed.
-- 55. A preview opened after a colourscheme change is coloured. Previews
--     opened on two files and closed with `q`, `<leader>jr` and `:close`
--     leave exactly one `ColorScheme` autocommand, the record preview's, in
--     an autocommand group of its own, never a preview's: the same one, by
--     its id, with one preview open, with two, and after each close. With
--     no preview open, a colourscheme change done by hand as in point 54
--     leaves each of the five highlight groups a link to its standard group
--     in the colour the new colourscheme gives it, read before any preview
--     opens again, and a preview opened afterwards on
--     `{"name":"second","id":2,"ok":true}` draws its keys, string, number
--     and literal in those colours in its first `:redraw`. Nothing is
--     raised or printed.
-- 56. Two previews are each coloured. With two JSONL files side by side,
--     each with its preview open on a record of another shape (a string,
--     a number and a literal at other columns), one `:redraw` draws the
--     keys, string, number and literal of both previews in their colours,
--     each its own record's. After `<leader>jr` in the first file closes
--     its preview, the next `:redraw` still draws the second file's preview
--     in its colours, and the first file's preview opened again is drawn in
--     its colours, beside the second's in its own, after one `:redraw`.
--     Nothing is raised or printed.
-- 57. A value that wraps is coloured on every screen row it takes. On a
--     record whose string value, forty words, is more than three times as
--     wide as the preview's window, the preview breaks that line at blanks
--     over three screen rows or more, every character of it on screen.
--     After a `:redraw` every character of the string is drawn with
--     `JsonlRecordString`, as one run: from its opening quote on the line's
--     first row, beside the key drawn with `JsonlRecordKey`, through the
--     rows between, to its closing quote on the last row. The comma after
--     the closing quote, on that last row, is not coloured, and the line
--     below, `"ok": true`, is drawn as its own spans say. The cells of the
--     indent a continued row starts with hold no text and are not read.
--     Nothing is raised or printed.
-- 58. Multi-byte characters do not shift the colours. A span's columns are
--     byte offsets, as the columns of the highlight it is given are, so a
--     character of several bytes before a span moves nothing. After a
--     `:redraw`, on `{"k":"héllo wörld","n":1}` the string is drawn with
--     `JsonlRecordString` through its closing quote, the comma after it in
--     no colour and `1` on the next line as a number; on
--     `{"ключ":"значение","ключ2":true}` each key is drawn with
--     `JsonlRecordKey` from its opening quote to its closing quote and the
--     colon after it in no colour; on `{"jp":"日本語","n":2}`, whose three
--     characters each take two cells, both cells of each are drawn with
--     `JsonlRecordString`. A string of `é` cut 5 characters past the
--     formatter's default limit is drawn with `JsonlRecordString` to its
--     closing quote, and its trim marker with `JsonlRecordTrimmed` from its
--     `…` to the end of the line. Nothing is raised or printed.
-- 59. A record is coloured in the redraw that first draws it. On the first
--     call of the waiting condition that finds a record's lines in the
--     preview's buffer, a `:redraw` made in that same call draws them in
--     their colours: for `{"name":"second","id":2}`, the record a
--     just-opened preview shows first, whose buffer holds an empty line
--     until then, and for `{"a":[true,null],"b":"x"}`, the record the
--     cursor moved to, whose lines replace the previous record's, held
--     until then. Nothing is raised or printed.
-- 60. A formatter failure's error is not coloured. Beside an unedited copy
--     of the record preview, a formatter that raises in the worker thread,
--     with the error `"key": 12` for one record and `"key": 12`,
--     `"quoted" text` and `12` on three lines for the next, text the
--     formatter itself gives spans to, makes that error the preview's body
--     under a title ending in `· formatting failed`. After a redraw no
--     character of it is drawn in a colour, none with any of the five
--     highlight groups, on every line, while each line is on screen. A
--     record that formatter formats, moved to afterwards, is drawn with its
--     keys, string, number and literal in their colours. Nothing is raised
--     or printed, and `<leader>jr` still closes the preview.
-- 61. Colouring returns with the next valid record. On the first call of
--     the waiting condition that finds each body in the preview, a `:redraw`
--     made in that same call draws `{"name":"first","id":1}` in its colours,
--     the decoder's message for `{"a": 1,` moved to next, and in its place
--     an empty record and one of only spaces and tabs, in no colour while
--     every byte of it is on screen, and `{"a":[true,null],"b":"x"}` moved
--     to after it in its colours. The first record edited in place with
--     `$x` into one that is not valid JSON is drawn in no colour, and edited
--     back with `p` in its colours again. Nothing is raised or printed.
-- 62. The record on screen stays coloured while the next one is being
--     formatted. With `{"name":"first","id":1}` shown in its colours, after
--     a move to a record of several megabytes, one object of 160 000
--     members, and to the same record cut short, which is not valid JSON,
--     the preview keeps the first record's lines until the next body is
--     written. A `:redraw!`, which draws every window again, also one whose
--     lines did not change, made right after the move and in every call of
--     the waiting condition before the next body is written, draws them in
--     their colours, with the request still running in two of those calls
--     at least. In the call that finds the next body, the same redraw draws
--     the record of several megabytes with its keys and strings in their
--     colours, and the decoder's message in no colour. Nothing is raised or
--     printed.
-- 63. A formatter that cannot be loaded leaves the preview working and
--     uncoloured. In the case of point 17 on a formatter file that is
--     missing or does not compile, the copy's main thread tries to load
--     that file too, once, when the copy loads, and fails as the worker
--     thread does. Beside a copy of its own, the preview is also closed by
--     `<leader>jr` after six `:redraw!` of it, each drawing every window
--     again, which report nothing: once the event loop has run after them,
--     the last error message and the message history are empty.
-- 64. The next record is unfolded after `zM`. With focus in the preview's
--     window, `zM` on a record of forty members puts every line but its
--     first and last into one closed fold, and `G` puts the preview's cursor
--     on its last line, past the preview's window. Back in the file, moving
--     the cursor to the next record, twelve members of two members each,
--     86 lines with its deepest lines at fold level 3, shows it from its
--     first line after a redraw, with the preview's cursor on it and no line
--     of it in a closed fold. Focus stays in the file's window throughout,
--     also in the call of the waiting condition that first finds the next
--     record's lines. Nothing is raised or printed.
-- 65. The next record is unfolded after `zR` on a shallower record. With
--     focus in the preview's window, `zR` on `{"a":{"b":1,"c":2},"d":"x"}`,
--     nested two deep, sets the preview's 'foldlevel' to 2, that record's
--     deepest fold level. Back in the file, moving the cursor to
--     `{"a":{"b":{"c":{"d":{"e":1,"f":2}}}}}`, nested five deep, whose
--     lines of fold levels 3 to 5 a 'foldlevel' of 2 would close, shows
--     that record with its deepest lines at fold level 5 and no line of it
--     in a closed fold. The same holds after `zM` then `zR` on the
--     shallower record. Focus stays in the file's window throughout, also
--     in the call of the waiting condition that first finds the deeper
--     record's lines. Nothing is raised or printed.
-- 66. The next record is unfolded after single folds were closed. With
--     focus in the preview's window, `za` on the line of `"b"` in
--     `{"a":{"b":1,"c":2},"e":"x"}` closes the lines of `"b"` and `"c"`
--     into one fold. Back in the file, a `TextChanged` with the record's
--     text unchanged starts no worker request, writes no lines (the
--     preview's change count is kept) and leaves that fold closed. The
--     record edited in the file into `{"a":{"b":7,"c":2},"e":"x"}`, of the
--     same shape, is shown with its deepest lines at fold level 2 and no
--     line of it in a closed fold. With that fold closed again, moving the
--     cursor to `{"a":{"b":3,"c":4},"e":"y"}`, also of the same shape,
--     shows it the same way. Focus stays in the file's window throughout,
--     also in the calls of the waiting condition that first find the
--     edited and the next record's lines. Nothing is raised or printed.
-- 67. The preview folds by indentation whatever the file's window folds by.
--     Opened from a file's window whose global values, written as
--     `:setglobal` writes them and read back before `<leader>jr`, are
--     'foldmethod' `expr` with the fold expression this config's markdown
--     filetype plugin writes (`v:lua.vim.treesitter.foldexpr()`), or
--     'foldenable' off, or 'foldlevel' 0, the preview's window has
--     'foldmethod' `indent` and 'foldenable' on as its local values, and
--     the fourteen lines of `{"a":{"b":1,"c":2},"d":[1,[2,3]],"e":"x"}`
--     have the fold levels 0, 1, 2, 2, 1, 1, 2, 2, 3, 3, 2, 1, 1, 0, with
--     no line in a closed fold. With focus in the preview's window, `za` on
--     the line of `"b"` closes it with the line of `"c"` into one fold, and
--     `za` again opens it. Back in the file, focus is in the file's window
--     with its cursor where it was. Nothing is raised or printed.
-- 68. The file's window and later windows keep their own folding. Opened
--     from a file's window whose global values are 'foldmethod' `marker`,
--     'foldlevel' 1 and 'foldenable' off, written as `:setglobal` writes
--     them, and whose local values are 'foldmethod' `manual`, 'foldlevel'
--     3 and 'foldenable' off, written as `:setlocal` writes them, the
--     file's window has those same local and global values once the record
--     appears, and again once `<leader>jr` in the file has closed the
--     preview. A window split off the preview's window, or off the file's,
--     onto another buffer has the file's window's global values, never
--     'foldmethod' `indent` or the preview's fold level. Focus stays in the
--     file's window throughout. Nothing is raised or printed.
-- 69. The fold unit is two spaces whatever 'shiftwidth' says. With the
--     editor's 'shiftwidth' 4, written as `:setglobal` writes it, which the
--     file's buffer takes when it opens, and again with 0, which means
--     'tabstop', 8 under `-u NONE`, the fourteen lines of
--     `{"a":{"b":1,"c":2},"d":[1,[2,3]],"e":"x"}` have the fold levels 0, 1,
--     2, 2, 1, 1, 2, 2, 3, 3, 2, 1, 1, 0 in the preview's window, read there
--     while focus stays in the file's, as at the editor's 8 (point 42). Once
--     the record appears the editor's global 'shiftwidth' and the file's
--     buffer's are what they were. Nothing is raised or printed.
-- 70. A trimmed array's marker line folds with its items. In
--     `{"items":[1,…,9999],"n":1}` the marker line `… 9,979 more items`,
--     indented like the twenty items above it, has their fold level, 2,
--     read in the preview's window while focus stays in the file's: the
--     record's lines have the levels 0, 1, then 2 down to the marker line,
--     then 1, 1, 0, so the marker line opens no fold of its own. With focus
--     in the preview's window, `za` on the line of the first item closes
--     the items and the marker line into one fold, the lines `"items": [`
--     and `],` staying out of it. In
--     `{"a":"x","text":"…","b":{"c":1,"t":"…","d":2},"n":1}`, whose two
--     strings are 5 characters longer than the formatter's default limit,
--     each line that ends in a cut string's marker has the fold level its
--     indent gives it, like the lines around it: 0, 1, 1, 1, 2, 2, 2, 1, 1,
--     0. Nothing is raised or printed.
-- 71. The preview keeps its own filetype and no parser, coloured and
--     folded. With syntax highlighting on, a treesitter highlighter started
--     on the filetype event of every filetype that has a parser and two
--     language servers standing in, the preview of
--     `{"a":{"b":1,"c":2},"d":[1,[2,3]],"e":"x"}` is drawn after a redraw
--     with its keys, numbers and string in their highlight groups and has
--     the fold levels 0, 1, 2, 2, 1, 1, 2, 2, 3, 3, 2, 1, 1, 0, read in its
--     window with focus in the file's. Its buffer then has the filetype
--     `jsonl-record`, no highlighter active on it, no parser created for
--     it, 'syntax' `jsonl-record`, not `json`, with no syntax item defined
--     in it, and no language server client attached, while the file's
--     buffer is highlighted, was given a parser and has both clients. The
--     config's treesitter plugin, set up afterwards, registers the json
--     parser for the `jsonl` filetype and none for `jsonl-record`, and no
--     string in its spec or in the options it sets nvim-treesitter up with,
--     key or value, names `jsonl-record`. Nothing is raised or printed.
-- 72. A closed fold is drawn as its fold line. With focus in the preview's
--     window, `za` on the line of `"b"` in `{"a":{"b":1,"c":2},"e":"x"}`
--     closes the lines of `"b"` and `"c"`; after a redraw every cell of the
--     one row that stands for them, their fold line, is drawn in the colour
--     `Folded` resolves to, none with any of the five highlight groups, its
--     text the fold's as Neovim gives it (`foldtextresult()`) filled to the
--     window's width, and the lines above and below it are drawn in their
--     colours as before `za`. After `zM` on
--     `{"a":{"b":1,"c":2},"d":[1,[2,3]],"e":"x"}` a redraw draws nothing in
--     a colour but the fold line of the lines between its braces, in
--     `Folded`, and after `zR` the first redraw that shows the record's
--     lines again draws them in their colours, as before `zM`. Nothing is
--     raised or printed.
-- 73. A closed fold gives its line count at the indent of the lines it
--     hides. With focus in the preview's window, `za` on the line of `"b"`
--     in `{"a":{"b":1,"c":2},"e":"x"}` closes the lines of `"b"` and `"c"`
--     into a fold whose text (`foldtextresult()`) is four spaces and
--     `+-- 2 lines`, and after `zM` the one fold left, of the five lines
--     between the braces, reads two spaces and `+-- 5 lines`. After a
--     redraw each fold line has its `+--` in the screen column where the
--     text of the first line it hides started, and is filled to the
--     window's width, every cell drawn in `Folded`, none with any of the
--     five highlight groups. After `zM` on one object of 4,998 members the
--     fold of the lines between its braces reads `+-- 4,998 lines`. `zc` on
--     the one line of `{"s":"word word … end"}` between its braces, which
--     takes two rows of the window, closes it alone into a fold that reads
--     `+-- 1 line`. Opened from a file's window whose global 'foldtext' is
--     this config's markdown fold text, written as `:setglobal` writes it,
--     the preview shows its own text, the file's window keeps its local and
--     global 'foldtext', and a window split off the preview's window, or off
--     the file's, onto another buffer has the file's window's global
--     'foldtext'. Focus is back in the file's window after each key.
--     Nothing is raised or printed.
-- 74. `<leader>jR` shows the record under the cursor in full form. With the
--     preview open on the second of the fixture file's three records, which
--     holds an array of 30 items and a string of 2,500 characters and is
--     shown trimmed in 2 places, `<leader>jR` in the file leaves the
--     preview's buffer holding exactly the lines the formatter gives the
--     record's text with no limits: all 30 items, and no line holding a
--     trim marker. The key adds and removes no window. In a JSONL buffer it
--     is mapped in Normal mode, local to the buffer, with its description.
--     Nothing is raised or printed.
-- 75. A long string is shown to its end in the full form. With the
--     preview on the fixture file's second record, `<leader>jR` leaves its
--     string value of 2,500 characters, which the trimmed form cuts after
--     2,000 with a trim marker, whole on one line of the preview's buffer:
--     the key, the whole string, its closing quote and the comma before the
--     next member, which is on the next line. The window wraps that one
--     line over more screen rows than one; the text is not broken. A key
--     longer than the formatter's string limit and a string value of 2,500
--     characters of two, three and four bytes, both cut in the trimmed
--     form, are whole as well, each on its one line, with no character cut
--     in two. No line of the full form holds a trim marker. Nothing is
--     raised or printed.
-- 76. Nothing is trimmed at any depth in the full form. On a record whose
--     array of 31 items holds, as its 25th item, an object with an array of
--     32 items, whose own 25th item is an array of 33 items, and a string of
--     2,600 characters, all of it past what the trimmed form shows,
--     `<leader>jR` leaves the preview's buffer holding exactly the lines the
--     formatter gives the record's text with no limits: every item of the
--     three arrays and the whole string, no trim marker at any depth, each
--     item past the 20th at the indent of the first 20, and the object and
--     the arrays inside it spread over lines of their own. Nothing is
--     raised or printed.
-- 77. `<leader>jR` again returns to the trimmed form. With the preview on
--     the fixture file's second record shown in full form, `<leader>jR` in
--     the file leaves the preview's buffer holding exactly the lines it held
--     before the first press, the formatter's with its default limits, trim
--     markers included. A third press shows the full form again and a
--     fourth the trimmed form. Each press changes the form of that same
--     record: the cursor stays on it, the title names it, and each press
--     writes the preview's buffer once, so no other record is shown in
--     between. The preview stays open throughout. Nothing is raised or
--     printed.
-- 78. Focus stays in the file when the form changes. With the preview on
--     the fixture file's second record, shown trimmed, and the file's
--     cursor on that record in column 5, `<leader>jR` in the file leaves the
--     current window the file's window and the current buffer its JSONL
--     buffer, the cursor on the same record and column, and the editor in
--     Normal mode, both right after the key and once the full form has
--     arrived, and so does the press that returns to the trimmed form. A
--     motion typed directly after the key moves the cursor in the file, not
--     in the preview. Nothing is raised or printed.
-- 79. Changing the form keeps the preview's window and buffer. With the
--     preview on the fixture file's second record, before `<leader>jR` in
--     the file, after it and after each of nine more presses, to the trimmed
--     form and back, the windows are the same ones, in the same order, with
--     the same widths, and the preview's window shows the same buffer, still
--     named after its file, with the filetype `jsonl-record`, unlisted and
--     not modifiable; there are as many buffers as before; the window still
--     wraps, shows no line numbers and no sign column, folds by indentation
--     and keeps every other option the preview writes in its window; and
--     every autocommand is the one there was before, by its id: none
--     removed, none added. Nothing is raised or printed.
-- 80. `<leader>jR` opens the preview in full form when it is closed. With
--     no preview open and the cursor on the fixture file's second record,
--     `<leader>jR` in the file adds exactly one window, whose buffer holds
--     no record until it holds exactly the lines the formatter gives the
--     record's text with no limits, written once: the trimmed form is never
--     shown on the way. `<leader>jR` again shows the trimmed form with the
--     preview still open, `<leader>jr` then closes it, and `<leader>jR`
--     after that opens a preview in full form again. Nothing is raised or
--     printed.
-- 81. A preview opened by `<leader>jR` is the preview `<leader>jr` opens.
--     With no preview open and the cursor on the fixture file's second
--     record in column 5, `<leader>jR` in the file opens the preview
--     directly to the right of the file's window. Focus stays in the file's
--     window, the cursor where it was, in Normal mode, right after the key
--     and once the full form has arrived. Its buffer is named after the
--     file, has the filetype `jsonl-record` and is unlisted and not
--     modifiable; with the same windows in the same order and widths, the
--     same buffers, window options and autocommands, each window and buffer
--     named rather than numbered, it is laid out as the preview
--     `<leader>jr` opened on that record and closed before. A move to
--     another record is followed. `q` in its window closes it and its
--     buffer is wiped. Opened again by `<leader>jR`, it closes once another
--     file is opened in the file's window, and once the file's window is
--     closed, its buffer wiped each time. Nothing is raised or printed.
-- 82. `<leader>jR` after a close by hand opens a preview in full form.
--     Closed with `:close` or `<C-w>c` in its window, with `:only` in the
--     file's window, or by wiping its buffer out, the preview is forgotten,
--     and the first `<leader>jR` in the file opens a preview directly to the
--     right of the file's window showing the record under the cursor in full
--     form, never spent on changing the form of the one already gone, both
--     once the close's teardown has finished and typed before it has. Focus
--     stays in the file's window, and that preview follows the cursor to
--     another record. Nothing is raised or printed.
-- 83. The title ends in `· full` in the full form. With the preview on the
--     fixture file's second record, 2,664 bytes, shown trimmed under
--     `record 2 of 3 · 3 KB · trimmed in 2 places`, `<leader>jR` in the file
--     shows it in full form under exactly `record 2 of 3 · 3 KB · full`:
--     `full` is the last part, after the size, introduced by ` · ` as every
--     part after the first is, and stands where the count of trimmed places
--     stood, so the title has no `trimmed in` part. The number, the count
--     and the size are those from before the key. Nothing is raised or
--     printed.
-- 84. The title gives the trimmed places again in the trimmed form. With
--     the preview on the fixture file's second record shown in full form,
--     `<leader>jR` in the file shows it trimmed under exactly
--     `record 2 of 3 · 3 KB · trimmed in 2 places`, the title from before
--     the first press: `full` is gone and the count of trimmed places is
--     back. The count is the one the formatter returned with the trimmed
--     lines of that request, never one kept from before: beside an unedited
--     copy of the record preview, a formatter that reports 7 trimmed places,
--     then 9 once the full form is shown, gives `· trimmed in 9 places`
--     after the second press. Nothing is raised or printed.
-- 85. The first title of a preview opened in full form says `full`. With
--     no preview open and the cursor on the fixture file's second record,
--     2,664 bytes, `<leader>jR` in the file opens a preview with no title
--     saying `trimmed`, right after the key or before the full form
--     arrives, and once it has, the title is exactly
--     `record 2 of 3 · 3 KB · full`: a preview opened in full form never
--     has a trimmed title, as it never has a trimmed body. `<leader>jR`
--     again gives exactly `record 2 of 3 · 3 KB · trimmed in 2 places`.
--     Nothing is raised or printed.
-- 86. The size in the title is the same in both forms: the size of the
--     record's text in the file, not of the lines shown. A record of 3,000
--     bytes trimmed in 1 place has exactly
--     `record 2 of 2 · 3 KB · trimmed in 1 place` in the trimmed form, and
--     after `<leader>jR` in the file exactly `record 2 of 2 · 3 KB · full`,
--     although the full form's lines, with their indentation, hold 10,488
--     bytes. A record of about 3.9 MB trimmed to three lines has exactly
--     `record 2 of 2 · 3.9 MB` then its form's ending in both forms. The
--     size stands directly after the count in both. Nothing is raised or
--     printed.
-- 87. The full form has no confirmation prompt and no size limit. In a
--     child Neovim with a terminal UI of its own, where a prompt would wait
--     for a key, with its preview showing in 23 lines the trimmed form of a
--     record of about 3.9 MB whose full form is 339,311 lines, `<leader>jR`
--     typed into that UI's terminal and nothing after it leaves the child in
--     Normal mode, never waiting for a key, until its preview holds as many
--     lines as the formatter gives the record's text with no limits, the
--     last of them `]`, which closes the record. Its command line stays
--     empty, and nothing is raised or printed.
-- 88. The title names the form only once the body shows it. On a record of
--     575 KB whose full form, 100,000 lines, takes long to prepare and whose
--     trimmed form is quick, `<leader>jR` in the file leaves the trimmed
--     form under exactly `record 2 of 2 · 575 KB · trimmed in 1 place` right
--     after the key and on every call of the waiting condition until the
--     full form arrives; on the call that finds the full lines the title is
--     exactly `record 2 of 2 · 575 KB · full`. `<leader>jR` again does the
--     same the other way: the full form under the full title until the
--     trimmed lines arrive under the trimmed title. No call sees one form's
--     title over the other form's body. Nothing is raised or printed.
-- 89. The full form of a record with nothing to trim has the same lines. On
--     a record with no array of more than 20 items and no string of more
--     than 2,000 characters (the fixture file's first record, and one whose
--     array and string are exactly at the formatter's default limits), and
--     on a record of one scalar, `42`, `"text"` or `null`, `<leader>jR` in
--     the file writes the preview's buffer once and leaves it holding
--     exactly the lines it held before, under a title that ends in
--     `· full`. Before the press, and after a second press, which writes the
--     same lines once more, the title ends with the size. Nothing is raised
--     or printed on any press.
-- 90. Moving to another record returns to the trimmed form. With the
--     fixture file's second record shown in full form, a move to its third
--     record, with `CursorMoved` sent, shows that record exactly as the
--     formatter formats it with its default limits, its long array with its
--     trim marker, under exactly `record 3 of 3 · 111 B · trimmed in 1
--     place`, with no `· full`, and starts exactly one formatting request.
--     The same after a move up with `k` from the third record shown in full
--     form onto the second, and after a jump with `G` from a second record
--     shown in full form over 197 records. One `<leader>jR` then shows the
--     record moved to in full form. Nothing is raised or printed.
-- 91. A record shown in full is trimmed when the cursor comes back to it.
--     With the fixture file's second record shown in full form, a move to
--     its third record and a move back, each with `CursorMoved` sent, show
--     the second record exactly as the formatter formats it with its default
--     limits, under exactly `record 2 of 3 · 3 KB · trimmed in 2 places`,
--     with no `· full`, each move starting exactly one formatting request:
--     nothing about a record's form is kept once the cursor leaves it. One
--     `<leader>jR` then shows it in full form again, and left and returned
--     to a second time it is trimmed again. Nothing is raised or printed.
-- 92. `<leader>jR` typed ahead of a move's event shows the record under the
--     cursor. With the fixture file's second record shown trimmed, and
--     again with it shown in full form, a move to its third record and
--     `<leader>jR` typed together in the file, with no `CursorMoved` sent
--     between them, as typeahead may leave it unsent, show the third record
--     in full form, exactly the formatter's lines with no limits, under
--     exactly `record 3 of 3 · 111 B · full`, and start exactly one
--     formatting request: the press shows the record the cursor is on,
--     never changes the form of the record shown, and does not format the
--     third record trimmed first. A `CursorMoved` sent afterwards starts no
--     request and leaves the preview's lines, change count and title as
--     they were. Nothing is raised or printed.
-- 93. `<leader>jr` closes the preview whichever form it shows. With the
--     fixture file's second record shown in full form, in a preview
--     `<leader>jr` opened and in one `<leader>jR` opened, `<leader>jr` in
--     the file closes the preview; it never takes the record back to the
--     trimmed form first, and the press starts no formatting request. The
--     windows are the ones from before the preview opened, and focus is in
--     the file's window with the cursor on the same record and column, in
--     Normal mode, right after the key and once every scheduled callback
--     has run. A move to another record afterwards opens no window.
--     Nothing is raised or printed.
-- 94. `q` and `<leader>jr` inside the preview close it whichever form it
--     shows. With the fixture file's second record shown in full form, in a
--     preview `<leader>jr` opened and in one `<leader>jR` opened, and
--     another window below the preview, `q` and `<leader>jr` typed with
--     focus in the preview's window each close the preview, open no window
--     and start no formatting request: the windows left are the file's and
--     the one below it, and focus is in the file's window with the cursor
--     on the same record and column, in Normal mode, right after the key
--     and once every scheduled callback has run. Nothing is raised or
--     printed.
-- 95. A preview opened again after a full one shows the record trimmed.
--     With the fixture file's second record shown in full form, in a
--     preview `<leader>jr` opened and in one `<leader>jR` opened, the
--     preview closed with `<leader>jr` in the file, with `q` in its window
--     or with `:close` there, also with the next key typed before the
--     close's teardown has finished, `<leader>jr` pressed again without
--     moving opens a preview showing the record exactly as the formatter
--     formats it with its default limits, under exactly
--     `record 2 of 3 · 3 KB · trimmed in 2 places`, with no `· full`: a new
--     preview knows nothing of the one before it. `<leader>jR` in its place
--     opens one showing exactly the formatter's lines with no limits, under
--     exactly `record 2 of 3 · 3 KB · full`. Nothing is raised or printed.
-- 96. An edited record stays in the full form. With the fixture file's
--     second record shown in full form, in a preview `<leader>jr` opened
--     and in one `<leader>jR` opened, an item of 1,000 characters typed at
--     the end of its array of 30 items, with `TextChanged` sent, shows
--     exactly the formatter's lines for the edited text with no limits, the
--     new item after all the others, under exactly
--     `record 2 of 3 · 4 KB · full`, the edited text's size. Edited into
--     text that is not valid JSON, the record shows the decoder's message
--     under `· not valid JSON`; edited back, it is shown in full form again
--     under `· full`. The same edit to the record shown trimmed shows it
--     trimmed, under `· trimmed in 2 places`. Nothing is raised or printed.
-- 97. The full form is valid JSON text with the record's value. With the
--     preview on the fixture file's second record, and on a record whose
--     array of 25 arrays of 25 items each and whose string of 2,800
--     characters as written the trimmed form cuts, whose strings hold
--     quotes, backslashes, `\u` escapes and `[`, `{`, `,` and `:`, in a key
--     too, and whose one other string is `… 3 more items`, the preview's
--     lines after `<leader>jR` in the file, joined with newlines, decode with
--     the built-in decoder to a value equal in depth to the decoded text of
--     the record. The string holding `…` is shown as written, and the full
--     form holds no other `…`. The trimmed form's lines, joined the same
--     way, do not decode to that value. Nothing is raised or printed.
-- 98. A record renumbered by an edit above it returns to the trimmed form.
--     With the fixture file's third record shown in full form, the first
--     record removed, so that the same text is record 2 under the cursor,
--     or a record added above it, making it record 4, with `TextChanged`
--     and `CursorMoved` sent in either order, shows the record exactly as
--     the formatter formats it with its default limits, under exactly
--     `record 2 of 2 · 111 B · trimmed in 1 place` or
--     `record 4 of 4 · 111 B · trimmed in 1 place`, with no `· full`, and
--     starts exactly one formatting request: "full" goes with the record's
--     number, whichever event of the edit reaches the preview first. A
--     record added after it, then removed, with both events sent in either
--     order, leaves its number alone: it starts no request and leaves the
--     preview's lines and change count as they were, under
--     `record 3 of 4 · 111 B · full`, then `record 3 of 3 · 111 B · full`.
--     Nothing is raised or printed.
-- 99. The full form keeps the record's key order and its numbers as
--     written. On a record whose members are `b`, then `a`, an array of 30
--     items, longer than the formatter's default limit, holding `1e3` and
--     `12345678901234567890` among the items the trimmed form shows and
--     `1.50`, `-0.0`, `1E+2`, `2e-10`, `-12345678901234567890123` and
--     `0.1000` among the 10 it hides, then `k`, a string holding `\u00e9`,
--     `\/` and `\n`, and `k` again, `<leader>jR` in the file leaves the
--     preview's buffer holding exactly the lines written out in the case:
--     the members in the record's order, `1.0` and every number digit for
--     digit as written, the escapes as written, never the characters they
--     stand for, and `k` twice. The full form is the record's text laid out,
--     never the record decoded and encoded again. Nothing is raised or
--     printed.
-- 100. Yanking the whole full preview gives the JSON text. With the
--      fixture file's second record shown in full form, in a preview
--      `<leader>jr` opened and in one `<leader>jR` opened, `ggyG` typed in
--      the preview's window, where no mapping matches `gg`, `y` or `G`,
--      leaves in the unnamed register, linewise, exactly the preview's
--      lines, one per line of its buffer: the string of 2,500 characters,
--      which the window wraps over more screen rows than one, is one line
--      of it, since wrapping belongs to the window. Its text decodes with
--      the built-in decoder to a value equal in depth to the decoded text
--      of the record. After `zM`, which closes every line but the first and
--      the last into one fold, `ggyG` yanks every line all the same. The
--      preview's buffer keeps its lines and its change count and is still
--      not modifiable, and nothing is raised. No key of its own copies the
--      record: Neovim's own keys do.
-- 101. A record that is not valid JSON shows the decoder's message,
--      whichever form is asked for: it has no full form, as it has no
--      trimmed one. With the preview on `{"a": 1,`, in a preview
--      `<leader>jr` opened and then given `<leader>jR`, and in one
--      `<leader>jR` opened, the preview's body is exactly the decoder's
--      message under exactly `record 2 of 3 · 8 B · not valid JSON`, never
--      `· full`: before the press, after each of three presses in the
--      file, each waited for until its formatting requests returned, and
--      after three typed together. The message is drawn in no colour, none
--      of the five highlight groups, while every byte of it is on screen.
--      Nothing is raised or printed, and `v:errmsg` stays empty.
-- 102. A blank record is one empty line, with no formatting request,
--      whichever form is asked for: it is decided on the main thread from
--      its text alone. With the preview on an empty record, and on a
--      record of only spaces and tabs, in a preview `<leader>jr` opened and
--      then given `<leader>jR`, and in one `<leader>jR` opened, the
--      preview's body is exactly one empty line under exactly
--      `record 2 of 3 · 0 B · empty line` (`4 B` for the spaces and tabs),
--      never `· full`: once opened and after each of two presses of
--      `<leader>jR` in the file, one asking for each form, each waited for
--      until its formatting requests returned. Neither the opening nor a
--      press starts a formatting request. Nothing is raised or printed.
-- 103. A formatter failure in the full form is reported as a failure: the
--      full form takes a path through the formatter the trimmed form does
--      not, no limits, and a raise there is the formatter's fault, never
--      the record's. Beside an unedited copy of the record preview, a
--      formatter that formats when given limits and raises when given none
--      shows the fixture file's second record in the trimmed form, under
--      `record 2 of 3 · 3 KB · trimmed in 2 places`; after `<leader>jR` the
--      preview's body is the error it raised, one line per line of it,
--      drawn in no colour although the formatter gives its text spans,
--      under exactly `record 2 of 3 · 3 KB · formatting failed`, with no
--      `· full` and no `· not valid JSON`; after `<leader>jR` again it shows
--      the trimmed form again. A formatter file that is missing beside the
--      copy or does not compile makes a preview `<leader>jR` opens show the
--      error loading it under that same title. Nothing is raised or
--      printed, so no `Luv thread:` message appears, and `<leader>jr` still
--      closes the preview.
-- 104. A large full record is prepared off the main thread: the check that
--      the text is JSON and the formatting without limits both run in a
--      worker thread, as for the trimmed form. On the record of point 88,
--      whose full form takes long to prepare, `<leader>jR` in the file
--      returns with the preview still showing the trimmed form under its
--      trimmed title, its buffer written no more, and the full form arrives
--      later, while the case waits; a sideways motion made in the file while
--      that request is running has moved the cursor before the preview shows
--      the full form. A small record, the fixture file's second, takes the
--      same path: it is not in full form when the key returns either. While
--      the preview opens and while it changes to the full form, the main
--      thread calls neither the JSON decoder nor the formatter's `format`.
--      Nothing is raised or printed.
-- 105. The form asked for last is the one shown: every formatting request
--      carries a serial number, a request for the other form of the same
--      record included, and only the latest one's result is written,
--      however the results arrive. On the record of point 88, shown
--      trimmed, `<leader>jR` twice in the file without waiting: the trimmed
--      form's result arrives while the full form's request is still running
--      and is written once, under exactly
--      `record 2 of 2 · 575 KB · trimmed in 1 place`; the full form's
--      result, arriving after it, writes nothing, leaving the preview's
--      lines, change count and title as they were. Three presses without
--      waiting then end on the full form under exactly
--      `record 2 of 2 · 575 KB · full`, written once. On a record of several
--      megabytes, one object of 160,000 members that both forms take long
--      to prepare, `<leader>jR` typed at once after `<leader>jr` opened the
--      preview ends on the full form under exactly
--      `record 2 of 2 · 3.6 MB · full`, written once, whichever result
--      returns first. Each case waits until every request it started has
--      returned before its final assertion. Nothing is raised or printed.
-- 106. A full result that arrives after a move to another record is not
--      written: a request that is running cannot be cancelled, so its
--      result is dropped when it returns. On the record of point 88, shown
--      trimmed in a file of three records, `<leader>jR` in the file and a
--      move with `j` onto a small record, the fixture file's third, with
--      `CursorMoved` sent, before the full form's request has returned:
--      the small record's trimmed form is written once, under exactly
--      `record 3 of 3 · 111 B · trimmed in 1 place`, while that request is
--      still running, and the full form's result, arriving after it,
--      leaves the preview's lines, change count and title as they were. A
--      move back with `k` then shows the record of point 88 trimmed, under
--      exactly `record 2 of 3 · 575 KB · trimmed in 1 place`, starting
--      exactly one formatting request. The case waits until the full
--      form's request has returned before its final assertion. Nothing is
--      raised or printed.
-- 107. A full result that arrives after the preview closed changes
--      nothing: a request that is running cannot be cancelled, and its
--      result is written only while the preview that started it is still
--      the file's preview. On the record of point 88, `<leader>jR` in the
--      file, in a preview `<leader>jr` opened or with no preview open, then
--      the preview closed with `<leader>jr` in the file or by wiping its
--      buffer out before the full form's request has returned: once that
--      request has returned no window appears, no buffer is created, focus
--      stays in the file, and nothing is raised or printed. Closed that way
--      and opened again with `<leader>jr` on the same record before the old
--      request has returned, the new preview shows the record trimmed,
--      under exactly `record 2 of 2 · 575 KB · trimmed in 1 place`, written
--      once, and its lines, change count and title are as they were once
--      the old request has returned. Each case asserts that the old request
--      had not returned when the preview closed or opened again, and waits
--      until it has returned before its final assertions.
-- 108. Quitting while a full record is being formatted exits cleanly, as
--      point 29 has it for the trimmed form: the full form of a very large
--      record is the longest request the preview starts. In the child
--      Neovim of point 29, its preview opened with `<leader>jR` on a record
--      of 3.9 MB, one array of 339,309 numbers whose trimmed form is quick
--      to prepare and whose full form is 339,311 lines, `:q` or `:qa`
--      typed while the full form is being formatted ends it as point 29
--      says, within `RESULT_LIMIT_MS` of the keys. Typed with the full form
--      shown, under exactly `record 2 of 2 · 3.9 MB · full`, and no request
--      running, the same quit ends it at once, within half a second. The
--      child also reports its preview's title when it typed the keys: none
--      while the full form was being formatted.
-- 109. The full form is coloured as the trimmed form is: its lines are the
--      formatter's, coloured from its token kinds during the redraw, for
--      the lines drawn, and nothing in it is a trim marker. With the
--      fixture file's second record shown in full form, in a preview
--      `<leader>jr` opened and in one `<leader>jR` opened, the first redraw
--      that draws the full form draws its keys with `JsonlRecordKey`,
--      `"fixture"` with `JsonlRecordString` and its items with
--      `JsonlRecordNumber`; scrolled so that the items past the 20th are on
--      screen, they are drawn with `JsonlRecordNumber`, and scrolled to its
--      last lines, `12` with `JsonlRecordNumber` and `true`, `false` and
--      `null` with `JsonlRecordLiteral`. Every line but the string's is on
--      screen whole in one of those views, and brackets, commas, colons and
--      indentation are drawn with none of the five groups; no character of
--      the full form, the string's line scrolled to the top included, is
--      drawn with `JsonlRecordTrimmed`. After `<leader>jR` again the trimmed
--      form's marker line `… 10 more items` is drawn with
--      `JsonlRecordTrimmed`. Nothing is raised or printed.
-- 110. A long string is in the string colour to its end: in the trimmed
--      form a cut string is two colours on one line, the string then its
--      marker; in the full form the whole string is the string colour.
--      With the fixture file's second record shown in full form, in a
--      preview `<leader>jr` opened and in one `<leader>jR` opened, its
--      string value of 2,500 characters is one line the window wraps over
--      more screen rows than it has. Seen with that line at the top of the
--      preview, then scrolled down it a window's height less one screen row
--      at a time (`gj`) to its last screen row, and with the preview's
--      cursor at its end (`$`), every character from the opening quote
--      through the closing quote is on screen in some view, drawn with
--      `JsonlRecordString` in every view it is in but where Neovim's `<<<`
--      covers it (`:help 'smoothscroll'`), beside the key drawn with
--      `JsonlRecordKey`; no character of the line is drawn with
--      `JsonlRecordTrimmed`, and the comma after the closing quote, on
--      screen, is drawn in no colour. So it is for a string of 2,500
--      characters of two, three and four bytes, some two cells wide, shown
--      in full form: its byte columns are its colours' columns. Nothing is
--      raised or printed.
-- 111. The full form folds, with every item in its array's fold. With the
--      fixture file's second record shown in full form, in a preview
--      `<leader>jr` opened and in one `<leader>jR` opened, its forty lines
--      have the fold levels their nesting implies, read in the preview's
--      window with focus in the file's: 0, 1, 1, then 2 for each of the
--      array's 30 items, the 30th as the 1st, where the trimmed form shows
--      20 and the marker line, then 1 for the lines from `],` to the last
--      member, and 0. With focus in the preview's window, `za` on the 30th
--      item closes all 30 items into one fold, the lines `"items": [` and
--      `],` staying out of it and, after `gg` and a redraw, on screen
--      directly above and below its fold line, whose text is four spaces
--      and `+-- 30 lines`, drawn in `Folded`; `za` again leaves no line in
--      a closed fold. `zM` then puts every line but the record's first and
--      last into one closed fold, and `zR` leaves no line in a closed fold.
--      Nothing is raised or printed.
-- 112. Each form appears from its top with every fold open: a change of
--      form writes new lines, and they appear as every record's lines
--      appear, whatever was scrolled to or closed in the form before. With
--      the fixture file's second record, `<leader>jR` in the file shows the
--      full form after `25Gzt` in the trimmed form, the trimmed form after
--      `za` on two nested folds of the full form, the full form after `zM`
--      in the trimmed form, and the trimmed form after `25Gzt` and `zM` in
--      the full form, each, after a redraw, from its first line with the
--      preview's cursor on it, no line in a closed fold and its deepest
--      lines at fold level 2. Right after the key and on every call of the
--      waiting condition until the other form arrives, the preview shows
--      the form it showed, under its title, with the same first line on
--      screen, the same cursor and the same closed folds. So it is on a
--      record whose full form takes long to prepare, after `12Gzt` and `zM`
--      in its trimmed form and `50000Gzt` and `zM` in its full form, seen
--      with the request running on two calls at least when the full form
--      is asked for. Nothing is raised or printed.
-- 113. `<leader>jR` exists only in JSONL buffers, as `<leader>jr` does. In
--      a JSONL buffer it is mapped in Normal mode, local to the buffer,
--      beside `<leader>jr`, and no mapping beginning with `<leader>j` is
--      global. In files of other filetypes opened afterwards it is not
--      mapped: point 30's cases compare both keys. Changing the JSONL
--      buffer's filetype to another unmaps both keys, and setting it back
--      to `jsonl` maps both again. So it is after either key was unmapped
--      by hand with `:nunmap <buffer>`: the filetype change raises nothing
--      and leaves neither key mapped. Nothing is raised or printed.
-- 114. `<leader>jR` has one description wherever it is bound. In a JSONL
--      buffer it is silent, and its description begins `JSONL:`, says
--      that it toggles showing the record under the cursor in full, and
--      differs from `<leader>jr`'s. The entry module binds it through one
--      function, given a buffer and an action: another buffer, bound
--      through it while the JSONL buffer is the current one, has the key
--      in Normal mode, local to that buffer and silent, with the identical
--      description, and the key there runs that action once and opens no
--      window. The JSONL buffer keeps its two keys, and `<leader>jR` there
--      still opens the preview in full form without running that action.
--      Nothing is raised or printed.
-- 115. `<leader>jR` inside the preview changes the form of the record it
--      shows. With focus moved into the preview's window and the fixture
--      record shown trimmed, `<leader>jR` there shows it in full form under
--      exactly `record 2 of 3 · 3 KB · full`, and pressed again trimmed
--      under exactly `record 2 of 3 · 3 KB · trimmed in 2 places`, each
--      press starting exactly one formatting request. Right after each
--      press and once its form arrived, focus is in the preview's window in
--      Normal mode and the windows are the ones from before the press.
--      Neither operation of the record source the preview was opened with
--      is called by the presses. In the preview's buffer the key is mapped
--      in Normal mode, local to that buffer, with the description it has in
--      the JSONL buffer, beside `<leader>jr`. Afterwards `q`, and in another
--      run `<leader>jr`, typed there still close the preview, starting no
--      request and leaving focus in the file's window. Nothing is raised or
--      printed.
-- 116. The full form works from any record source. Called with a record
--      source over a buffer of prose, where the source maps line 3 to
--      record 30 and gives its JSON text, holding an array of 30 items, and
--      a count of 340 from a table, the record preview's `toggle_full`
--      opens the preview directly to the right of that buffer's window,
--      focus left there, showing exactly the formatter's lines for that
--      text with no limits under exactly `record 30 of 340 · 108 B · full`,
--      never `· not valid JSON`: the number, the count and the text come
--      from the source, never from the buffer's lines. Called again, it
--      shows exactly the trimmed form under exactly `record 30 of 340 ·
--      108 B · trimmed in 1 place`, each call starting exactly one
--      formatting request. `<leader>jR` in a JSONL buffer goes through the
--      same `toggle_full`: each press calls it once, with a record source
--      over that buffer, and never calls `toggle`. Nothing is raised or
--      printed.
-- 117. `<leader>jR` with the cursor on no record leaves the preview as it
--      is. With a record source over a buffer of prose that answers none
--      on the lines between its records, the preview showing a record
--      trimmed, and in another run in full form, and the cursor moved
--      onto such a line, the record preview's `toggle_full` fetches no
--      record from the source and starts no formatting request, and leaves
--      the windows, the preview's lines, their change count and the title
--      as they were once every request has returned: the record stays in
--      the form it was shown in. With no preview open and the cursor on
--      such a line, `toggle_full` opens the preview, adding one window,
--      fetches no record and raises nothing; a move onto a record then
--      shows exactly that record's trimmed lines under exactly `record 12
--      of 340 · 107 B · trimmed in 1 place`, starting exactly one
--      formatting request. Nothing is raised or printed. What a preview
--      opened on none shows before its first record is not pinned.
-- 118. Two files each keep their own form. With two JSONL files side by
--      side, each with its preview open on its second record trimmed,
--      `<leader>jR` in the first shows that file's record in full form
--      under exactly `record 2 of 3 · 3 KB · full`, and leaves the second's
--      lines, their change count and its title as they were; `<leader>jR`
--      in the second then shows the second's record in full form, leaving
--      the first's as it was. A move to another record in the second file
--      shows that record trimmed and leaves the first's preview as it was,
--      and `<leader>jR` in the first then shows its record trimmed: it was
--      still in full form. Each press and the move start exactly one
--      formatting request and leave the windows as they were. With the
--      first file's record one whose full form takes long to prepare,
--      `<leader>jR` in the first file and then in the second writes the
--      second's full form while the first's request still runs, the first's
--      preview still as it was; the first's full result, arriving after it,
--      is written into the first file's preview only, under exactly
--      `record 2 of 3 · 575 KB · full`: the second's lines, their change
--      count and its title are as they were. Nothing is raised or printed.
--
-- The spec tests the checkout it lives in; see the bootstrap in
-- tests/jsonl_record_preview_fixtures.lua.
--
-- Drives the REAL key by feeding it, except in four cases, which call the
-- record preview's `toggle` (two of them), its `toggle_full` (one) or both
-- (one) with a record source of their own, since that interface is what
-- they pin. One more case binds `<leader>jR` through the entry module's
-- function in a buffer of its own, to an action of its own, and feeds it
-- there. The spec reads only
-- what a user would see:
-- the windows, their layout, their widths and the first and last line each
-- shows,
-- the lines of a buffer and its change count (`b:changedtick`), the value
-- the built-in decoder gives a buffer's lines joined with newlines, the
-- text of the unnamed register after a yank, line by line and as the
-- built-in decoder reads it, and its type (`getregtype()`), the fold
-- level of each line
-- of a window as Neovim reports it (`foldlevel()`) and whether it is in a
-- closed fold (`foldclosed()`) and where that fold ends (`foldclosedend()`),
-- the text Neovim gives a closed fold (`foldtextresult()`), the records of
-- the file
-- on disk and whether its buffer is modified, focus, the cursor of a window,
-- the mode, whether a key is mapped in a buffer, its description there and
-- whether it is silent,
-- which mappings beginning with `<leader>j` there are, in which mode, and
-- whether each is global or local to the current buffer, which mappings
-- local to a buffer begin with `z`, whether a mapping matches keys about
-- to be typed in a buffer (`mapcheck()`),
-- whether a macro is being recorded, the title in the preview's winbar as
-- Neovim evaluates it, whole whatever the window's width, and whether a
-- window has a winbar, the options of a window as `:set`, `:setlocal` and
-- `:setglobal` show them, a buffer's 'shiftwidth' as `:setlocal` and
-- `:setglobal` show it and the unit `shiftwidth()` gives in a window, how
-- many columns are in front of a window's text,
-- how many screen rows a
-- window's lines take and where a character of a line is on screen,
-- whether a buffer exists or is listed, its name and what a statusline's
-- `%t` shows of it, the colour each character of a window's text is drawn
-- in on screen, in every cell it takes, and the colour of every cell of a
-- closed fold's fold line, after a `:redraw`, matched against
-- the colours highlight groups resolve to, and how a highlight group is
-- defined, the
-- `ColorScheme` autocommands as `nvim_get_autocmds()` lists them (id,
-- autocommand group, description), and every autocommand on every event
-- `getcompletion()` lists (id, event, autocommand group, buffer or pattern,
-- description; in one case without the id, each buffer by its name),
-- the record
-- preview's own table of each token kind's highlight group and the group it
-- links to (`HIGHLIGHT_OF_TOKEN_KIND`), which five cases walk, two of them
-- without pressing a key, one against the formatter's own list of token
-- kinds (`TOKEN_KINDS`),
-- its 'buftype', 'swapfile', 'modified' and 'modifiable' and its swap file
-- name, how many buffers there are, the files in a directory and the size
-- of a file on disk, a buffer's 'filetype', its 'syntax' and the syntax
-- items defined in it, the language server clients attached to it, whether
-- a treesitter highlighter is active on it, whether a parser can be made
-- for it and whether one has been, the parser a filetype is parsed with,
-- whether the config's highlight guard turns highlighting off for a buffer
-- and the strings in its treesitter plugin's spec and setup options,
-- the last error message and the message history, and of a child
-- Neovim its exit code, the signal that ended it, if one did, its error
-- output, how long it took to exit after the keys by this Neovim's clock,
-- the worker requests it had started and returned and its preview's title
-- when it typed the keys, and the layout of its windows as it reports
-- them, and of a child Neovim with a terminal UI its mode as
-- `nvim_get_mode()` reports it, the UIs attached to it, the line count and
-- last line of its preview's buffer, the command-line row of its screen,
-- its last error message and its message history. Script mode sends no
-- `CursorMoved` or `CursorMovedI` after a motion, and no `TextChanged` or
-- `TextChangedI` after an edit, so the cases send them after each one (one
-- case types a move and `<leader>jR` together and sends `CursorMoved` only
-- after both; one removes or adds a record through `nvim_buf_set_lines()`,
-- which leaves the cursor on the record's text, and sends `TextChanged` and
-- `CursorMoved` in either order);
-- nothing redraws by itself either, so the colour cases run `:redraw`, eleven
-- of them inside their waiting condition, one of those `:redraw!` (point
-- 62), one case runs `:redraw!` six times and reads no colour (point
-- 63), one runs `:redraw` once and reads no colour (point 64), and one
-- runs `:redraw` each time a form arrives and reads no colour (point 112).
-- The spec gives `@property`, `@string`, `@number`, `@boolean` and
-- `DiagnosticInfo`, the groups the preview's highlight groups link to,
-- five colours of its own before its first colour case; one case gives
-- each of them another colour in turn and puts the spec's back afterwards.
-- Two cases do by hand what `:colorscheme` does (`:highlight clear`, the
-- five groups given a new colourscheme's colours, `ColorScheme` sent), one
-- of them then again with the spec's colours.
-- Seven cases put an unedited copy of the record preview behind the key:
-- three beside a formatter of its own, one of them reporting a count of
-- trimmed places it reads from a file the case rewrites, and four beside one
-- that raises, for every record, for some of them or when given no limits,
-- does not compile, or is missing. Four cases
-- count calls of the JSON decoder and of the formatter's `format` on the main
-- thread, at seams with the real signatures, instead of timing anything.
-- One case records the highlight groups defined while it recolours, by
-- wrapping `nvim_set_hl()` with its real signature. One case records the
-- buffers a treesitter parser is created for, by wrapping
-- `vim.treesitter.languagetree.new()` with its real signature. Thirty-two
-- cases count the worker requests `<leader>jr`, `<leader>jR`, `q`, `toggle`,
-- `toggle_full`,
-- the moves and the records removed or added start
-- and how many have returned, by wrapping `vim.uv.new_work()` and its
-- after-work callback with their real signatures; a child Neovim counts its
-- own the same way. Two cases count the records their own record source is
-- asked for. One case counts the calls on the record source `<leader>jr`
-- hands the record preview, through the fixtures'
-- `open_preview_counting_source_calls`, which wraps `toggle`, `toggle_full`
-- and that source's two operations with their real signatures. One case
-- records the calls `<leader>jR` in a JSONL buffer makes on the record
-- preview's `toggle` and `toggle_full` through the fixtures'
-- `with_the_record_preview_operations_wrapped`, which wraps them with their
-- real signatures. Two cases
-- type an edit or `:w` in the preview's window, seven type `q` there, three
-- type `<leader>jr` there, one types `<leader>jR` twice
-- there, six type `za` there, one types `za`, then `zM`, there, one types
-- `zM`, `zo` and `zR` there, one types `zM` and `G` there, one types `zM`
-- there, one types `zc` there, one types `zR`, and `zM` then `zR`, there,
-- one types `zM`, then `zR`, there, one types `ggyG`, then `zM` and
-- `ggyG`, there, one types `34Gzb`, `35Gzt` and `36Gzt`, then `25Gzb`,
-- there, one types `33Gza`, `gg`, `33Gza`, `zM` and `zR` there,
-- and three type `2G$` and a redraw there; one types `35G0zt` and `2G0zt`,
-- then `gj` with a count, then `35G$` and `2G$`, each with a redraw, there;
-- one types `25Gzt`, `33Gza` and `39Gza`, `zM`, and `25Gzt` and `zM`, then
-- `12Gzt`, `50000Gzt`, `zM` and `zM`, each with a redraw, there.
-- Six cases close the preview
-- by hand: `:close` or `<C-w>c` typed in its window, `:only` typed in the
-- file's window, or its buffer wiped out; four more close it with
-- `<leader>jr` or by wiping its buffer out while a record is being
-- formatted: two while a record of several megabytes is, two while the
-- full form of a record that takes long to prepare is. Eight cases open
-- another
-- file in the file's window or close the file's window; two of them look at
-- the mappings in the files they open, and set a buffer's filetype by hand
-- with `:setlocal filetype=`. One more sets a JSONL buffer's filetype by
-- hand with `:setlocal filetype=`, also after unmapping each key by hand
-- with `:nunmap <buffer>`. Six cases open a second JSONL file in a
-- window split off the first file's, to its right, and open a preview in
-- each. Four cases wipe the
-- file's buffer out, one of them having Neovim reuse it for another file.
-- Three cases start a child Neovim with the file and its preview open and
-- type `:q` or `:qa` in it, since a quit that works would end this one; two
-- of them also type it while a record is being formatted: one of several
-- megabytes, and the full form of one of 3.9 MB, its preview opened with
-- `<leader>jR`. One case starts a child Neovim with a terminal UI of its own,
-- in a pseudo terminal, with the file and its preview open, and types
-- `<leader>jR` into its terminal (`chansend()`), since without a UI
-- `confirm()` returns its default choice and no prompt waits (`:help -l`).
-- It ends both the terminal UI and the editor server that UI starts
-- (`:help startup-tui`) when it ends, and at the latest five times
-- `RESULT_LIMIT_MS` after the child listens, so a child waiting for a key
-- fails the case instead of hanging the spec.
-- Eight cases change the editor's window options, 'wrap' in two, the line
-- numbers, sign column and fold column in the third, 'foldenable' in the
-- fourth, 'foldmethod' and 'foldexpr' in the fifth, 'foldmethod',
-- 'foldexpr', 'foldenable' and 'foldlevel' in the sixth, 'foldmethod',
-- 'foldlevel' and 'foldenable' in the seventh, and 'foldtext' in the eighth,
-- and put them back afterwards. One case changes the editor's 'shiftwidth',
-- to 4 and to 0,
-- and puts it back afterwards. Two cases give the file's window fold
-- options of its own as local values, which leave with its buffer: a
-- 'foldlevel' and 'foldenable' in one, and a 'foldmethod' too in the other.
-- One case changes the working directory and puts it back
-- afterwards. One case empties `$PATH`, checks that no `jq` is found, and
-- puts it back afterwards. One case records the buffers the entry module
-- attaches to, by
-- wrapping its `attach` with its real signature. Two cases stand in two
-- language servers, answered in the editor itself, one started on the
-- filetype event of the JSON filetypes and one enabled for every file, and
-- two give the JSON filetypes a parser and start a treesitter highlighter
-- on the filetype event of every filetype that has one; each takes them
-- away afterwards. Two cases set the config's treesitter plugin up with a
-- stand-in for nvim-treesitter's `configs` module, which records the
-- options it is given, and take the stand-in and the `jsonl` filetype's
-- parser away afterwards. One case turns syntax highlighting on, and off
-- afterwards.
--
-- Run with: nvim --headless -u NONE -l tests/jsonl_record_preview_spec.lua

local spec_directory = (debug.getinfo(1, "S").source:gsub("^@", "")):match("^(.*)[/\\]")
---@type SpecHelper
local _H = dofile(spec_directory .. "/spec_helper.lua")
local test, assert_eq, assert_deep_eq = _H.test, _H.assert_eq, _H.assert_deep_eq

---@type JsonlRecordPreviewFixtures
local _J = dofile(spec_directory .. "/jsonl_record_preview_fixtures.lua")
local open_jsonl_file, type_keys, move_in_the_file, open_preview, wait_for_preview_lines =
  _J.open_jsonl_file, _J.type_keys, _J.move_in_the_file, _J.open_preview, _J.wait_for_preview_lines
local has_winbar, open_another_window_below, title_in_winbar =
  _J.has_winbar, _J.open_another_window_below, _J.title_in_winbar

---@type SpecFixtures
local _F = dofile(spec_directory .. "/fixtures.lua")

--- Types `keys`, which change the file's buffer, then sends `TextChanged`,
--- which script mode does not send after an edit (`:help TextChanged`).
---@param keys string
local function edit_in_the_file(keys)
  type_keys(keys)
  vim.api.nvim_exec_autocmds("TextChanged", {})
end

---@module "andrew.jsonl.json_formatter"
local json_formatter = dofile(_J.checkout .. "/lua/andrew/jsonl/json_formatter.lua")

--- The lines the preview shows for `record`: the formatter's, with its default
--- limits.
---@param record string
---@return string[] lines
local function formatted_lines(record)
  return (json_formatter.format(record, json_formatter.DEFAULT_LIMITS))
end

--- The lines the preview shows for `record` in full form: the formatter's,
--- with no limits.
---@param record string
---@return string[] lines
local function full_lines(record)
  return (json_formatter.format(record))
end

--- How many places the formatter trims `record` in with its default limits:
--- the count it returns with the lines.
---@param record string
---@return integer trimmed_places
local function trimmed_places(record)
  local _, places = json_formatter.format(record, json_formatter.DEFAULT_LIMITS)
  return places
end

--- The built-in decoder's message for `record`, computed here on the main
--- thread; asserts that the decoder rejects it.
---@param record string
---@return string
local function decoder_message(record)
  local is_json, message = pcall(vim.json.decode, record)
  _H.assert_false(is_json, "the decoder rejects " .. record .. ":")
  return tostring(message)
end

--- Empties the last error message and the message history, which the
--- harness's own output fills in script mode, so that
--- `assert_nothing_raised_or_printed` sees only what comes after.
local function forget_errors_and_messages()
  vim.cmd("messages clear")
  vim.v.errmsg = ""
end

--- Asserts that nothing was raised and nothing printed since
--- `forget_errors_and_messages`: an error in a mapping, an autocommand or a
--- scheduled callback is reported, not raised (`:help v:errmsg`), and a
--- print shows only in the message history.
local function assert_nothing_raised_or_printed()
  assert_eq(vim.v.errmsg, "", "error message:")
  assert_eq(vim.fn.execute("messages"), "", "message history:")
end

--- Closes every other window, wipes out every buffer and opens a new buffer
--- with no name, holding `lines` when given; returns its window and the
--- buffer. Given no lines, the buffer stays unmodified, so `:edit` reuses it
--- (`:help buffer-reuse`).
---@param lines? string[]
---@return integer window
---@return integer buffer
local function open_a_buffer_with_no_name(lines)
  vim.cmd("silent! only")
  vim.cmd("silent! %bwipeout!")
  vim.cmd.enew()
  local window, buffer = vim.api.nvim_get_current_win(), vim.api.nvim_get_current_buf()
  if lines then
    vim.api.nvim_buf_set_lines(buffer, 0, -1, false, lines)
  end
  return window, buffer
end

---@class JsonlTableRecordSourceCalls
---@field fetches integer calls of the source's record(), which a case resets

--- A record source over `buffer` that takes everything from tables and never
--- from the buffer's lines: the record number of the line the cursor of the
--- current window is on from `record_number_of_line`, none for a line it does
--- not hold, and each record's JSON text from `text_of_record`, in a source of
--- 340 records. Returns it and the count of the records fetched from it.
---@param buffer integer
---@param record_number_of_line table<integer, integer>
---@param text_of_record table<integer, string>
---@return JsonlRecordSource source
---@return JsonlTableRecordSourceCalls source_calls
local function record_source_from_tables(buffer, record_number_of_line, text_of_record)
  ---@type JsonlTableRecordSourceCalls
  local source_calls = { fetches = 0 }
  ---@type JsonlRecordSource
  local source = {
    buffer = buffer,
    ---@return integer?
    record_number_at_cursor = function()
      return record_number_of_line[vim.api.nvim_win_get_cursor(0)[1]]
    end,
    ---@param record_number integer
    ---@return JsonlRecord
    record = function(record_number)
      source_calls.fetches = source_calls.fetches + 1
      return { text = text_of_record[record_number], number = record_number, count = 340 }
    end,
  }
  return source, source_calls
end

--- Opens a buffer of prose with no name, the cursor on its third line, and
--- returns its window and a record source over it, from
--- `record_source_from_tables`, that makes that line record 30 of 340, with
--- the JSON text `text_of_record_30`. No line of the prose is JSON, so a
--- preview that read the buffer's lines could only call them not valid JSON.
---@param text_of_record_30 string
---@return integer prose_window
---@return JsonlRecordSource source
local function open_prose_with_a_record_source(text_of_record_30)
  local prose = {
    "Dear reader,",
    "these lines are prose, not records.",
    "The cursor rests here, on the third line of this short note.",
    "None of them is JSON,",
    "so a preview reading them could only call them not valid JSON.",
  }
  decoder_message(prose[3])
  local prose_window, prose_buffer = open_a_buffer_with_no_name(prose)
  vim.api.nvim_win_set_cursor(prose_window, { 3, 4 })
  local source = record_source_from_tables(prose_buffer, { 4, 9, 30, 31, 77 }, {
    [4] = '{"name":"four"}',
    [9] = '{"name":"nine","n":9}',
    [30] = text_of_record_30,
    [31] = '["thirty-one"]',
    [77] = '{"name":"seventy-seven"}',
  })
  return prose_window, source
end

--- Opens a buffer of prose with no name, whose lines 1, 3 and 5 are records
--- 12, 13 and 14 of 340 and whose lines 2 and 4, between them, are on no
--- record, with the cursor on line 2, runs what the wipe-out of a previous
--- preview's buffer deferred, and returns its window, a record source over
--- it from `record_source_from_tables` that answers none on lines 2 and 4,
--- and the count of the records fetched from it.
---@param text_of_record table<integer, string> the JSON text of records 12, 13 and 14
---@return integer prose_window
---@return JsonlRecordSource source
---@return JsonlTableRecordSourceCalls source_calls
local function open_prose_with_lines_of_no_record(text_of_record)
  local prose_window, prose_buffer = open_a_buffer_with_no_name({
    "The first turn: its prompt and its response.",
    "",
    "The second turn, which took two steps.",
    "",
    "The third turn.",
  })
  vim.api.nvim_win_set_cursor(prose_window, { 2, 0 })
  -- Runs the close the wipe-out of a previous preview's buffer deferred.
  _J.run_scheduled_callbacks()
  local source, source_calls =
    record_source_from_tables(prose_buffer, { [1] = 12, [3] = 13, [5] = 14 }, text_of_record)
  return prose_window, source, source_calls
end

--- The records `{"id":1}` to `{"id":<count>}`, one per line of a JSONL file.
---@param count integer
---@return string[]
local function records_of_ids(count)
  ---@type string[]
  local records = {}
  for id = 1, count do
    records[id] = ('{"id":%d}'):format(id)
  end
  return records
end

--- The text of a record holding an array and a string each exactly at the
--- formatter's default limits, `{"items":[1,…],"text":"aaa…"}`.
---@return string
local function record_at_the_limits()
  local limits = json_formatter.DEFAULT_LIMITS
  return '{"items":' .. _J.json_array_of_numbers(limits.array_items) .. ',"text":"' .. ("a"):rep(limits.string_characters) .. '"}'
end

--- The text of a record the formatter trims in one place, 67 bytes: an
--- array of 5 numbers more than its default limit, `[1,2,…,25]`.
---@return string
local function record_trimmed_in_one_place()
  local record = _J.json_array_of_numbers(json_formatter.DEFAULT_LIMITS.array_items + 5)
  assert_eq(trimmed_places(record), 1, "places trimmed in the record of one long array:")
  return record
end

--- The text of a record holding one JSON object of `member_count` members,
--- `{"k1":"value 1",...}`: the formatter never trims an object, so it gives
--- `member_count + 2` lines.
---@param member_count integer
---@return string
local function json_object_of_members(member_count)
  ---@type string[]
  local members = {}
  for number = 1, member_count do
    members[number] = ('"k%d":"value %d"'):format(number, number)
  end
  return "{" .. table.concat(members, ",") .. "}"
end

--- The text of a record of several megabytes that keeps a worker thread busy
--- for a while: one object of 160 000 members.
---@return string
local function record_of_several_megabytes()
  local record = json_object_of_members(160000)
  _H.assert_true(#record >= 3 * 1024 * 1024, "the record holds several megabytes, " .. #record .. " bytes:")
  return record
end

--- The text of a record of 4,089,446 bytes, about 3.9 MB, whose trimmed
--- form is three lines: one object holding one string, which the
--- formatter's default limits cut in 1 place.
---@return string
local function record_of_3_9_megabytes_trimmed_to_three_lines()
  local record = '{"t":"' .. ("a"):rep(4089446 - 8) .. '"}'
  assert_eq(#record, 4089446, "bytes of the record:")
  assert_eq(trimmed_places(record), 1, "places trimmed in the record:")
  return record
end

--- The text of a record of 4,071,709 bytes, about 3.9 MB: one array of
--- 339,309 numbers, which the formatter's default limits cut in 1 place.
--- Its trimmed form is 23 lines and quick to prepare; its full form is
--- 339,311 lines and keeps a worker thread busy for a while.
---@return string
local function record_of_3_9_megabytes_long_to_prepare_in_full_form()
  local record = "[" .. table.concat(vim.fn.range(10000000001, 10000339309), ",") .. "]"
  assert_eq(#record, 4071709, "bytes of the record, about 3.9 MB:")
  assert_eq(trimmed_places(record), 1, "places trimmed in the record:")
  return record
end

--- Waits, at most `RESULT_LIMIT_MS`, for `window` to show exactly `expected`,
--- lines too many to print, then asserts it with a message that names only
--- the line counts and the first line that differs.
---@param window integer
---@param expected string[]
local function wait_for_many_preview_lines(window, expected)
  local buffer = vim.api.nvim_win_get_buf(window)
  -- The lines arrive in one write, so the count tells when they are in.
  vim.wait(_J.RESULT_LIMIT_MS, function()
    return vim.api.nvim_buf_line_count(buffer) == #expected
  end, 10)
  local shown = vim.api.nvim_buf_get_lines(buffer, 0, -1, false)
  local differs_at = 1
  while differs_at <= #expected and shown[differs_at] == expected[differs_at] do
    differs_at = differs_at + 1
  end
  _H.assert_true(
    _H.deep_equal(shown, expected),
    ("preview lines: %d shown, %d expected; line %d is %s, expected %s"):format(
      #shown,
      #expected,
      differs_at,
      vim.inspect(shown[differs_at]),
      vim.inspect(expected[differs_at])
    )
  )
end

--- The first two lines of the buffer in `window`: enough to tell the one
--- empty line of a preview that shows no record yet from a record, and few
--- to print.
---@param window integer
---@return string[]
local function first_two_lines(window)
  return vim.api.nvim_buf_get_lines(vim.api.nvim_win_get_buf(window), 0, 2, false)
end

--- Asserts that `preview_buffer`, shown in `preview_window`, still holds
--- `expected`, written no more since its change count was `change_count`, as
--- a late result, or a move onto a line of no record, must leave it. Only
--- the first two lines and the line count are compared: the lines of a
--- record of several megabytes, written by mistake, are too many to print.
---@param preview_window integer
---@param preview_buffer integer
---@param expected string[]
---@param change_count integer
---@param moment string when, for the failure message
local function assert_preview_unchanged(preview_window, preview_buffer, expected, change_count, moment)
  assert_eq(
    vim.api.nvim_buf_get_changedtick(preview_buffer),
    change_count,
    moment .. " change count of the preview's buffer:"
  )
  assert_deep_eq(first_two_lines(preview_window), { expected[1], expected[2] }, moment .. " first two preview lines:")
  assert_eq(vim.api.nvim_buf_line_count(preview_buffer), #expected, moment .. " preview line count:")
end

--- The parts of the title of the preview in `window`, split at each ` · `,
--- which introduces every part after the first.
---@param window integer
---@return string[]
local function title_parts(window)
  return vim.split(title_in_winbar(window), " · ", { plain = true })
end

--- The part of the title of the preview in `window` that names the record
--- and the count: the first of its `title_parts`.
---@param window integer
---@return string
local function record_and_count_in_title(window)
  return title_parts(window)[1]
end

---@class JsonlPreviewAsShown
---@field buffer integer the preview's buffer
---@field lines string[] its lines
---@field change_count integer its change count (`b:changedtick`)
---@field title string the title in its winbar

--- What the preview in `preview_window` shows: its buffer, lines, change
--- count and title.
---@param preview_window integer
---@return JsonlPreviewAsShown
local function preview_as_shown(preview_window)
  local buffer = vim.api.nvim_win_get_buf(preview_window)
  return {
    buffer = buffer,
    lines = vim.api.nvim_buf_get_lines(buffer, 0, -1, false),
    change_count = vim.api.nvim_buf_get_changedtick(buffer),
    title = title_in_winbar(preview_window),
  }
end

--- Asserts that `preview_window` still shows what `as_shown` holds.
---@param preview_window integer
---@param as_shown JsonlPreviewAsShown
---@param moment string when, for the failure message
local function assert_preview_as_it_was(preview_window, as_shown, moment)
  assert_preview_unchanged(preview_window, as_shown.buffer, as_shown.lines, as_shown.change_count, moment)
  assert_eq(title_in_winbar(preview_window), as_shown.title, moment .. " title:")
end

--- Runs `action` and asserts that it fetched no record from the source whose
--- fetches `source_calls` counts, started no formatting request and left the
--- windows and the preview in `preview_window`, its lines, their change count
--- and its title, as they were once every request has returned.
---@param preview_window integer
---@param source_calls JsonlTableRecordSourceCalls
---@param action fun()
---@param moment string when, for the failure message
local function assert_fetches_nothing_and_leaves_the_preview(preview_window, source_calls, action, moment)
  local as_shown = preview_as_shown(preview_window)
  local windows = vim.api.nvim_list_wins()
  source_calls.fetches = 0
  local requests = _J.count_worker_requests_during(action)
  _J.wait_for_every_request_to_return(requests)
  assert_eq(source_calls.fetches, 0, moment .. " records fetched:")
  assert_eq(requests.started, 0, moment .. " formatting requests started:")
  assert_deep_eq(vim.api.nvim_list_wins(), windows, moment .. " windows:")
  assert_preview_as_it_was(preview_window, as_shown, moment)
end

--- Of exactly two formatting requests counted in `requests`, asserts that
--- one had returned, the other still running, when the preview in
--- `preview_window` was seen to be written, and that the other's result,
--- arriving after it, writes nothing: once every request has returned, the
--- preview's lines, change count and title are as they were. Call it right
--- after the wait that saw the write, with nothing that runs events in
--- between: `requests.returned` rises as the other result returns. Assert
--- what the preview shows before calling it, so that a wrong form fails on
--- a message that names it.
---@param preview_window integer
---@param requests JsonlWorkerRequests
---@param moment string when, for the failure message
local function assert_the_late_result_writes_nothing(preview_window, requests, moment)
  local returned_when_written = requests.returned
  local as_written = preview_as_shown(preview_window)
  _J.wait_for_every_request_to_return(requests)
  assert_eq(requests.started, 2, moment .. " requests started:")
  assert_eq(returned_when_written, 1, moment .. " requests returned when the preview was written:")
  assert_preview_as_it_was(preview_window, as_written, moment .. " once every request returned,")
end

--- Asserts that exactly one line of the buffer in `preview_window` holds
--- the string `text` whole, and that the window wraps that line, wider than
--- the window, over at least as many screen rows as its width needs; returns
--- the line's number and its screen rows.
--- 'wrap' changes how a line is displayed, never the text in the buffer
--- (:help 'wrap'); with 'linebreak' a line can take more rows than its width
--- needs, so the rows are bounded from below. nvim_win_text_height() works
--- for a line off the window's screen, and takes closed folds into account:
--- call this with no fold closed.
---@param preview_window integer
---@param text string
---@param moment string when, for the failure message
---@return integer line
---@return integer rows the screen rows the window wraps the line over
local function the_one_wrapped_line_holding(preview_window, text, moment)
  local lines = _J.preview_lines(preview_window)
  ---@type integer[]
  local lines_holding_the_string = {}
  for number, line in ipairs(lines) do
    if line:find(text, 1, true) then
      table.insert(lines_holding_the_string, number)
    end
  end
  assert_eq(#lines_holding_the_string, 1, moment .. " lines of the preview's buffer holding the whole string:")
  local string_line = lines_holding_the_string[1]
  local rows = vim.api.nvim_win_text_height(preview_window, { start_row = string_line - 1, end_row = string_line - 1 }).all
  local fewest_rows = math.ceil(vim.fn.strdisplaywidth(lines[string_line]) / vim.api.nvim_win_get_width(preview_window))
  _H.assert_true(fewest_rows > 1, moment .. " the string's line is wider than the preview's window:")
  _H.assert_true(rows >= fewest_rows, moment .. " screen rows of the string's line, " .. rows .. ", at least " .. fewest_rows .. ":")
  return string_line, rows
end

--- The text of a record of exactly `byte_count` bytes, 15 to 4,015, that the
--- formatter shows whole: an object of two strings of letters,
--- `{"a":"aaa…","b":"bbb…"}`, each within the formatter's default string
--- limit.
---@param byte_count integer
---@return string
local function record_of_bytes(byte_count)
  local a_count = math.floor((byte_count - 15) / 2)
  local record = '{"a":"' .. ("a"):rep(a_count) .. '","b":"' .. ("b"):rep(byte_count - 15 - a_count) .. '"}'
  assert_eq(#record, byte_count, "bytes of the record:")
  assert_eq(trimmed_places(record), 0, "places trimmed in the record:")
  return record
end

---@class JsonlMainThreadJsonWork
---@field decoder_calls integer calls of vim.json.decode() on the main thread
---@field format_calls integer calls of the formatter's format() on the main thread

--- Runs `action` with the record preview loaded afresh by the key's
--- `require`, so that what it keeps from loading is counted too, and counts
--- the calls of the JSON decoder and of the formatter's `format` the main
--- thread makes meanwhile. A worker thread has a Lua state of its own
--- (`:help lua-loop-threading`), so its calls are never counted.
--- The `format` of every formatter loaded meanwhile by `dofile`, `loadfile`
--- or `require` is counted. Everything replaced is put back afterwards, also
--- when `action` raises.
---@param action fun()
---@return JsonlMainThreadJsonWork
local function count_main_thread_json_work(action)
  ---@type JsonlMainThreadJsonWork
  local counts = { decoder_calls = 0, format_calls = 0 }

  ---@param filename? string
  ---@return boolean
  local function is_formatter_path(filename)
    return filename ~= nil and vim.endswith(filename, "/json_formatter.lua")
  end

  --- A copy of `formatter` whose `format` is counted: the formatter itself,
  --- which `require` hands out again, is left as it is.
  ---@param formatter table
  ---@return table
  local function with_counted_format(formatter)
    local real_format = formatter.format --[[@as fun(text: string, limits: JsonTrimLimits?): string[], integer]]
    local copy = vim.tbl_extend("force", {}, formatter)
    ---@param text string
    ---@param limits JsonTrimLimits?
    ---@return string[] lines
    ---@return integer trimmed_places
    copy.format = function(text, limits)
      counts.format_calls = counts.format_calls + 1
      return real_format(text, limits)
    end
    return copy
  end

  local real_record_preview = package.loaded["andrew.jsonl.record_preview"] --[[@as table?]]
  local real_decode = vim.json.decode
  local real_dofile = _G.dofile
  local real_loadfile = _G.loadfile
  local real_require = _G.require

  -- `require` loads a module again once `package.loaded` holds nothing for it
  -- (`:help package.loaded`).
  package.loaded["andrew.jsonl.record_preview"] = nil
  -- `vim.json.decode` rejects an `opts` that is nil, so it is passed on only
  -- when it is given.
  ---@param str string
  ---@param opts? vim.json.decode.Opts
  ---@return any
  ---@diagnostic disable-next-line: duplicate-set-field
  vim.json.decode = function(str, opts)
    counts.decoder_calls = counts.decoder_calls + 1
    if opts == nil then
      return real_decode(str)
    end
    return real_decode(str, opts)
  end
  ---@param filename? string
  ---@return any ...
  ---@diagnostic disable-next-line: duplicate-set-field
  _G.dofile = function(filename)
    if is_formatter_path(filename) then
      return with_counted_format(real_dofile(filename))
    end
    return real_dofile(filename)
  end
  ---@param filename? string
  ---@param mode? loadmode
  ---@param env? table
  ---@return function?
  ---@return string? error_message
  ---@diagnostic disable-next-line: duplicate-set-field
  _G.loadfile = function(filename, mode, env)
    local chunk, error_message = real_loadfile(filename, mode, env)
    if chunk == nil or not is_formatter_path(filename) then
      return chunk, error_message
    end
    ---@param ... any the chunk's arguments, passed on untouched
    ---@return table
    return function(...)
      return with_counted_format(chunk(...))
    end, error_message
  end
  ---@param modname string
  ---@return unknown
  ---@return unknown loaderdata
  ---@diagnostic disable-next-line: duplicate-set-field
  _G.require = function(modname)
    ---@type any, any
    local module, loader_data = real_require(modname)
    if modname == "andrew.jsonl.json_formatter" then
      return with_counted_format(module), loader_data
    end
    return module, loader_data
  end

  local ok, err = pcall(action)

  package.loaded["andrew.jsonl.record_preview"] = real_record_preview
  vim.json.decode = real_decode
  _G.dofile = real_dofile
  _G.loadfile = real_loadfile
  _G.require = real_require
  if not ok then
    error(err, 0)
  end
  return counts
end

--- Asserts that `counts`, from `count_main_thread_json_work`, holds no call
--- of the JSON decoder and none of the formatter's `format`.
---@param counts JsonlMainThreadJsonWork
---@param moment? string when, for the failure message
local function assert_no_main_thread_json_work(counts, moment)
  assert_deep_eq(
    counts,
    { decoder_calls = 0, format_calls = 0 },
    (moment and moment .. " " or "") .. "calls on the main thread of the JSON decoder and of the formatter's format:"
  )
end

--- Asserts that focus is in the file: the current window is `file_window`, the
--- current buffer `file_buffer`, the cursor at `cursor` and the mode Normal.
---@param file_window integer
---@param file_buffer integer
---@param cursor integer[] the cursor as `nvim_win_get_cursor()` gives it
---@param moment string when, for the failure message
local function assert_focus_in_the_file(file_window, file_buffer, cursor, moment)
  assert_eq(vim.api.nvim_get_current_win(), file_window, moment .. " current window:")
  assert_eq(vim.api.nvim_get_current_buf(), file_buffer, moment .. " current buffer:")
  assert_deep_eq(vim.api.nvim_win_get_cursor(0), cursor, moment .. " cursor:")
  assert_eq(vim.api.nvim_get_mode().mode, "n", moment .. " mode:")
end

--- Puts the cursor of `file_window` on record 2, in column 5: a column other
--- than 0, so that a cursor sent to the start of the record, or one column
--- left by leaving Insert mode, shows. Sends no event and runs no scheduled
--- callback.
---@param file_window integer
local function put_the_cursor_in_column_5_of_record_2(file_window)
  vim.api.nvim_win_set_cursor(file_window, { 2, 5 })
end

--- Types <C-w>l in the file's window and asserts that the preview's window is
--- the current one: otherwise keys typed next would change the file.
---@param preview_window integer
local function enter_the_preview(preview_window)
  type_keys("<C-w>l")
  assert_eq(vim.api.nvim_get_current_win(), preview_window, "current window after <C-w>l:")
end

--- Opens another window below `preview_window` and returns it. Closing the
--- preview's window gives its space to this window (`:help 'equalalways'`),
--- and Neovim makes it the current window rather than the file's (seen in
--- Neovim 0.12 and 0.13; no help text says so). So focus found in the file's
--- window after a close shows that the close put it there, which it would
--- not show with the file's window the only one left.
---@param preview_window integer
---@return integer window
local function open_a_window_below_the_preview(preview_window)
  return open_another_window_below(preview_window)
end

--- Types `keys` with focus in the preview's window, then <C-w>h on its own,
--- and asserts that focus is back in the file with the cursor at `cursor`.
--- A fold key that finds no fold reports E490 and the keys typed after it
--- are not run, so <C-w>h is never typed with them.
---@param file_window integer
---@param file_buffer integer
---@param preview_window integer
---@param keys string
---@param cursor integer[] the cursor as `nvim_win_get_cursor()` gives it
---@param moment string when, for the failure message
local function type_in_the_preview_and_come_back(
  file_window,
  file_buffer,
  preview_window,
  keys,
  cursor,
  moment
)
  enter_the_preview(preview_window)
  type_keys(keys)
  type_keys("<C-w>h")
  assert_focus_in_the_file(file_window, file_buffer, cursor, moment)
end

--- Asserts that the windows are `windows`, side by side from left to right,
--- and no other: the same window ids, so a window replaced by another shows
--- too.
---@param windows integer[]
---@param moment string when, for the failure message
local function assert_windows_side_by_side(windows, moment)
  ---@type table[]
  local leaves = {}
  for _, window in ipairs(windows) do
    leaves[#leaves + 1] = { "leaf", window }
  end
  assert_deep_eq(vim.fn.winlayout(), { "row", leaves }, moment .. " layout:")
end

--- Asserts that the windows are the file's window with the preview directly
--- to its right, and no other.
---@param file_window integer
---@param preview_window integer
---@param moment string when, for the failure message
local function assert_preview_beside_the_file(file_window, preview_window, moment)
  assert_windows_side_by_side({ file_window, preview_window }, moment)
end

--- Opens a JSONL file holding `records` with the cursor on record
--- `cursor_record`, presses `<leader>jr` and waits for the preview to show
--- that record.
---@param records string[]
---@param cursor_record integer
---@return integer file_window
---@return integer file_buffer
---@return integer preview_window
local function open_file_with_preview_shown(records, cursor_record)
  local file_window = open_jsonl_file(records, cursor_record)
  local preview_window = open_preview()
  wait_for_preview_lines(preview_window, formatted_lines(records[cursor_record]))
  return file_window, vim.api.nvim_win_get_buf(file_window), preview_window
end

--- Asserts that `expected` is what the formatter gives `record` with no
--- limits, opens a JSONL file whose second record is `record` with the
--- preview showing it trimmed, presses `<leader>jR` in the file and waits for
--- the preview to hold exactly `expected`; nothing is raised or printed.
---@param record string
---@param expected string[]
local function assert_full_record_key_shows(record, expected)
  assert_deep_eq(full_lines(record), expected, "the formatter's lines with no limits:")
  local _, _, preview_window = open_file_with_preview_shown({ '{"id":1}', record }, 2)
  forget_errors_and_messages()

  _J.press_full_record_key_and_wait_for(preview_window, expected)

  assert_nothing_raised_or_printed()
end

--- The numbers `first` to `last` as the items of an array, each on its own
--- line at `indent`, each followed by a comma.
---@param first integer
---@param last integer
---@param indent string
---@return string[]
local function item_lines(first, last, indent)
  ---@type string[]
  local lines = {}
  for item = first, last do
    table.insert(lines, indent .. item .. ",")
  end
  return lines
end

--- The lines of `record` in its two forms: trimmed, the formatter's with its
--- default limits, and full, with no limits. Asserts first that the two
--- forms differ, with `message` when they do not: were they the same, a
--- case pressing `<leader>jR` would pass with one form shown.
---@param record string
---@param message string the failure message when the two forms are the same
---@return string[] trimmed_lines
---@return string[] full_lines
local function differing_forms_of(record, message)
  local trimmed, full = formatted_lines(record), full_lines(record)
  _H.assert_false(_H.deep_equal(full, trimmed), message)
  return trimmed, full
end

--- The lines of the fixture record, record 2 of the fixture file, in its two
--- forms, as `differing_forms_of` gives them. Asserts first that the record
--- is trimmed in 2 places.
---@return string[] trimmed_lines
---@return string[] full_lines
local function forms_of_the_fixture_record()
  local record = _J.FIXTURE_FILE_RECORDS[2]
  assert_eq(trimmed_places(record), 2, "the fixture record's trimmed places:")
  return differing_forms_of(record, "the fixture record's two forms differ")
end

--- Scrolls the preview in `preview_window` to its last line as a user does,
--- from the file and back, and asserts that it is scrolled: a scroll that
--- silently did nothing would let every later assertion pass.
---@param preview_window integer
---@param line_count integer the number of lines the preview shows
---@param moment string when, for the failure message
local function scroll_the_preview_to_its_end(preview_window, line_count, moment)
  type_keys("<C-w>lG<C-w>h")
  _H.assert_true(
    line_count > vim.api.nvim_win_get_height(preview_window),
    moment .. " the record is longer than the preview's window:"
  )
  assert_deep_eq(vim.api.nvim_win_get_cursor(preview_window), { line_count, 0 }, moment .. " preview cursor:")
  _H.assert_true(
    vim.fn.getwininfo(preview_window)[1].topline > 1,
    moment .. " the preview is scrolled past its first line:"
  )
end

---@class JsonlWindowSplitOff
---@field window integer the window opened, on a new buffer
---@field moment string what it was split off, for the failure message

--- Opens a window on a new buffer below `preview_window`, then one below
--- `file_window`, both without focus, and returns them in that order.
---@param preview_window integer
---@param file_window integer
---@return JsonlWindowSplitOff[]
local function windows_split_off_onto_another_buffer(preview_window, file_window)
  ---@type { split_off: integer, name: string }[]
  local windows_to_split = {
    { split_off = preview_window, name = "the preview's window" },
    { split_off = file_window, name = "the file's window" },
  }
  ---@type JsonlWindowSplitOff[]
  local split_off = {}
  for _, window_to_split in ipairs(windows_to_split) do
    split_off[#split_off + 1] = {
      window = open_another_window_below(window_to_split.split_off),
      moment = "a window split off " .. window_to_split.name .. " onto another buffer, ",
    }
  end
  return split_off
end

--- Window option values by name, as `nvim_get_option_value()` gives them.
---@alias JsonlWindowOptionValues table<string, boolean|integer|string>

--- Runs `action` with the window options `values`, by name, written as the
--- current window's global values, as `:setglobal` writes them
--- (`:help nvim_set_option_value()`), and puts the values from before back
--- afterwards, also when `action` raises. They are the values this config
--- writes with `:set`, and the ones a buffer new to the window, a JSONL file
--- opened in it or the preview's split off it, takes (`:help local-options`).
--- `action` leaves the same window current: each window has its own global
--- values, and they are put back in the current one (`:help vim.go`).
--- A buffer option such as 'shiftwidth' is written the same way: its global
--- value is the editor's, the one every buffer created afterwards takes.
---@param values JsonlWindowOptionValues
---@param action fun()
local function with_editor_window_options(values, action)
  ---@type JsonlWindowOptionValues
  local real_values = {}
  for name, value in pairs(values) do
    real_values[name] = vim.api.nvim_get_option_value(name, { scope = "global" })
    vim.api.nvim_set_option_value(name, value, { scope = "global" })
  end
  local ran, error_raised = pcall(action)
  for name, value in pairs(real_values) do
    vim.api.nvim_set_option_value(name, value, { scope = "global" })
  end
  if not ran then
    error(error_raised, 0)
  end
end

--- Puts an unedited copy of the record preview behind the key, runs `action`
--- with the path of the formatter beside the copy, and puts the real record
--- preview back, also when `action` raises. The copy finds the formatter
--- beside its own file, so it loads that one, in the worker thread too: the
--- real formatter, held in `json_formatter` and changed by
--- `formatter_changes`, Lua lines run before it is returned, or, without
--- `formatter_changes`, no file at all. The preview the copy opens closes
--- only by a press of `<leader>jr` made inside `action`.
---@param formatter_changes string[]?
---@param action fun(formatter_path: string)
local function with_a_copy_of_the_record_preview_behind_the_key(formatter_changes, action)
  local directory = _F.make_tmp_dir()
  vim.uv.fs_copyfile(_J.checkout .. "/lua/andrew/jsonl/record_preview.lua", directory .. "/record_preview.lua")
  local formatter_path = directory .. "/json_formatter.lua"
  if formatter_changes then
    ---@type string[]
    local formatter_lines = {
      ("local json_formatter = dofile(%q)"):format(_J.checkout .. "/lua/andrew/jsonl/json_formatter.lua"),
    }
    vim.list_extend(formatter_lines, formatter_changes)
    formatter_lines[#formatter_lines + 1] = "return json_formatter"
    vim.fn.writefile(formatter_lines, formatter_path)
  end
  local real_record_preview = package.loaded["andrew.jsonl.record_preview"] --[[@as table?]]
  ---@module "andrew.jsonl.record_preview"
  local copied_record_preview = dofile(directory .. "/record_preview.lua")
  -- The key requires the record preview each time it is pressed, and
  -- `require` returns what `package.loaded` holds (`:help package.loaded`).
  package.loaded["andrew.jsonl.record_preview"] = copied_record_preview

  local ran, error_raised = pcall(action, formatter_path)
  package.loaded["andrew.jsonl.record_preview"] = real_record_preview
  if not ran then
    error(error_raised, 0)
  end
end

---@class JsonlSeenInInsertMode
---@field window integer the current window
---@field cursor integer[] the cursor of the current window

--- Types `keys`, which enter Insert mode in `file_buffer`, and, still in
--- Insert mode, before the `<Esc>` that ends the typed keys, sends `event`,
--- which script mode does not send after typing (`:help CursorMovedI`,
--- `:help TextChangedI`), and waits for `preview_window` to show `expected`.
--- The keys end with an `<Esc>` of their own: Insert mode left pending would
--- start the next case's keys in Insert mode. The preview is read by an
--- Insert-mode mapping, where an error is reported, not raised, so the mapping
--- only records what it sees and the assertions that the mode was Insert and
--- the lines were shown come afterwards.
---@param file_buffer integer
---@param keys string
---@param event vim.api.keyset.events
---@param preview_window integer
---@param expected string[]
---@return JsonlSeenInInsertMode seen in Insert mode, while the preview was read
local function wait_for_preview_lines_in_insert_mode(file_buffer, keys, event, preview_window, expected)
  ---@type string?, boolean?, string?
  local mode_seen, lines_shown, lines_error
  ---@type JsonlSeenInInsertMode
  local seen = { window = -1, cursor = {} }
  vim.keymap.set("i", "<Plug>(read-the-preview)", function()
    vim.api.nvim_exec_autocmds(event, {})
    lines_shown, lines_error = pcall(wait_for_preview_lines, preview_window, expected)
    mode_seen = vim.api.nvim_get_mode().mode
    seen = { window = vim.api.nvim_get_current_win(), cursor = vim.api.nvim_win_get_cursor(0) }
  end, { buffer = file_buffer, desc = "Spec: read the preview in Insert mode" })

  type_keys(keys .. "<Plug>(read-the-preview)<Esc>")

  assert_eq(mode_seen, "i", "mode while the preview was read:")
  _H.assert_true(lines_shown, "in Insert mode, " .. tostring(lines_error))
  return seen
end

--- How a window lets go of the JSONL file: closed with <C-w>c, or replaced
--- by another file opened in it.
---@alias JsonlWindowLeaving "closed"|"replaced"

--- Edits a new temporary text file in the current window: another file
--- opened in place of the one shown there.
local function edit_another_file()
  local path = vim.fn.tempname() .. ".txt"
  vim.fn.writefile({ "another file" }, path)
  vim.cmd.edit(vim.fn.fnameescape(path))
end

--- Closes `file_window`, the JSONL file's window and the current one, with
--- <C-w>c, after opening a window on a new buffer below it, without focus,
--- so that that window, not the preview, takes the file's window's space and
--- focus, and the preview is not the last window. Returns that window.
---@param file_window integer
---@return integer other_window
local function close_the_files_window(file_window)
  local other_window = open_another_window_below(file_window)
  type_keys("<C-w>c")
  return other_window
end

--- Waits, at most `RESULT_LIMIT_MS`, for `preview_window` to be closed, then
--- asserts it. The preview closes in a callback deferred until the window or
--- buffer being torn down has finished, and in script mode a deferred
--- callback runs only inside `vim.wait()`.
---@param preview_window integer
---@param moment string when, for the failure message
local function wait_for_the_preview_to_close(preview_window, moment)
  vim.wait(_J.RESULT_LIMIT_MS, function()
    return not vim.api.nvim_win_is_valid(preview_window)
  end, 10)
  _H.assert_false(vim.api.nvim_win_is_valid(preview_window), moment .. " the preview's window is open:")
end

--- Moves the cursor of `file_window`, which shows `file_buffer`, the JSONL
--- file holding the three `records`, to record 3, presses `<leader>jr`, and
--- asserts that the preview opens as on a fresh file: beside the file, on
--- record 3, under `expected_title`, its buffer named after the file, focus
--- left in the file, and nothing raised or printed. Returns the preview's
--- window.
---@param file_window integer
---@param file_buffer integer
---@param records string[]
---@param expected_title string
---@param moment string when, for the failure message
---@return integer preview_window
local function assert_preview_opens_as_on_a_fresh_file(file_window, file_buffer, records, expected_title, moment)
  vim.api.nvim_win_set_cursor(file_window, { 3, 0 })
  forget_errors_and_messages()

  local preview_window = open_preview()

  assert_preview_beside_the_file(file_window, preview_window, moment .. " after <leader>jr,")
  wait_for_preview_lines(preview_window, formatted_lines(records[3]))
  assert_eq(title_in_winbar(preview_window), expected_title, moment .. " title:")
  -- The closed preview's buffer is gone: a buffer still holding that name
  -- would leave the new one unnamed.
  assert_eq(
    vim.api.nvim_buf_get_name(vim.api.nvim_win_get_buf(preview_window)),
    vim.api.nvim_buf_get_name(file_buffer) .. " [record]",
    moment .. " name of the preview's buffer:"
  )
  assert_focus_in_the_file(file_window, file_buffer, { 3, 0 }, moment .. " after <leader>jr,")
  assert_nothing_raised_or_printed()
  return preview_window
end

--- How the preview is closed by hand: `:close` or <C-w>c typed in its
--- window, `:only` typed in the file's window, or its buffer wiped out from
--- the file's window.
---@alias JsonlClosedByHand ":close in the preview"|"<C-w>c in the preview"|":only in the file's window"|"the preview's buffer wiped out"

--- How a case closes the preview: by hand, with `q` in its window, or with
--- `<leader>jr` in the file.
---@alias JsonlClosing JsonlClosedByHand|"q in the preview"|"<leader>jr in the file"

--- Every way of closing the preview by hand, in the order the cases try them.
---@type JsonlClosedByHand[]
local ways_to_close_by_hand =
  { ":close in the preview", "<C-w>c in the preview", ":only in the file's window", "the preview's buffer wiped out" }

--- Closes `preview_window`, the preview of the file whose window is the
--- current one, `how`, and asserts that its window is gone. Runs no
--- scheduled callback: what the close deferred is still to run.
---@param preview_window integer
---@param how JsonlClosing
---@param moment string when, for the failure message
local function close_the_preview(preview_window, how, moment)
  if how == "<leader>jr in the file" then
    type_keys("<leader>jr")
  elseif how == "q in the preview" then
    enter_the_preview(preview_window)
    type_keys("q")
  elseif how == ":close in the preview" then
    enter_the_preview(preview_window)
    type_keys(":close<CR>")
  elseif how == "<C-w>c in the preview" then
    enter_the_preview(preview_window)
    type_keys("<C-w>c")
  elseif how == ":only in the file's window" then
    type_keys(":only<CR>")
  else
    vim.cmd.bwipeout(vim.api.nvim_win_get_buf(preview_window))
  end
  _H.assert_false(vim.api.nvim_win_is_valid(preview_window), moment .. " the preview's window is open:")
end

--- Closes `preview_window` `route`, as `close_the_preview` does, and,
--- unless the next key is typed ahead, runs what the close deferred:
--- keys typed one by one let the event loop run it before the next key
--- arrives, while a key typed ahead arrives before the closed preview is
--- forgotten.
---@param preview_window integer
---@param route JsonlClosing
---@param is_typed_ahead boolean
---@param moment string when, for the failure message
local function close_the_preview_before_the_next_key(preview_window, route, is_typed_ahead, moment)
  close_the_preview(preview_window, route, moment)
  if not is_typed_ahead then
    _J.run_scheduled_callbacks()
  end
end

---@class JsonlChildNeovim
---@field keys string typed in the child once its main loop runs
---@field setup? string a Lua chunk run before the keys, given the file's window and buffer and the fixtures as `...`; none when not given
---@field records? string[] the records of the JSONL file it opens, `{ '{"id":1}', '{"id":2}' }` when not given
---@field cursor_record? integer the record the cursor is on when the preview is opened, the last one when not given
---@field is_opened_in_full_form? boolean the preview is opened with `<leader>jR`, in full form, instead of with `<leader>jr`; with `<leader>jr` when not given
---@field typed_while_formatting? boolean the keys are typed at once, while the record is being formatted, instead of once its title is shown
---@field exit_limit_ms? integer how long after the keys the child is given to exit, `RESULT_LIMIT_MS` when not given

---@class JsonlChildNeovimWindows
---@field layout table the layout of its windows, each named `file`, `preview` or `other`
---@field errmsg string its last error message

---@class JsonlChildNeovimBeforeTheKeys: JsonlWorkerRequests
---@field title string its preview's title, as Neovim evaluates it; empty before the first write

---@class JsonlChildNeovimRun
---@field code integer its exit code
---@field signal integer the signal that ended it, 0 when none did: a Neovim that crashes ends by a signal, with exit code 0 (`:help vim.SystemCompleted`)
---@field stderr string its error output
---@field before_the_keys JsonlChildNeovimBeforeTheKeys? the worker requests it had started, and of those returned, and its preview's title, when it typed the keys; nil when it never typed them
---@field after_the_keys JsonlChildNeovimWindows? its windows, when it was still running after the keys
---@field milliseconds_after_the_keys number? how long it took to exit after the keys, by this Neovim's clock
---@field details string what each exit code means, how long the exit took, the signal that ended it and what the child wrote, for a failure message

--- Writes `child_script` into a new temporary directory, and `records`
--- beside it as a file of their own, not passed through the child's
--- environment, which cannot hold a record of several megabytes. Returns the
--- directory, the script's path and the environment a child needs to find
--- this checkout's fixtures and the records.
---@param child_script string
---@param records string[]
---@return string directory
---@return string script
---@return table<string, string|integer> env
local function write_child_neovim_files(child_script, records)
  local directory = _F.make_tmp_dir()
  local script = directory .. "/child.lua"
  vim.fn.writefile(vim.split(child_script, "\n"), script)
  local records_path = directory .. "/records.jsonl"
  vim.fn.writefile(records, records_path)
  return directory,
    script,
    {
      JSONL_FIXTURES = _J.checkout .. "/tests/jsonl_record_preview_fixtures.lua",
      JSONL_RECORDS = records_path,
    }
end

--- Starts a child Neovim, `-u NONE` like this one, that loads this
--- checkout's record preview through its fixtures, opens a JSONL file of
--- `child.records` on `child.cursor_record`, presses `<leader>jr`, or
--- `<leader>jR` when it is opened in full form, and, unless the keys are
--- typed while the record is being formatted, waits for the record's title,
--- then runs `child.setup` and types `child.keys` once its main loop runs.
--- It counts the worker requests it starts, at `vim.uv.new_work()`, and
--- those that have returned, and writes them, with its preview's title, to
--- its output as one line just before it types the keys. A child still running
--- after the keys writes a second line, the layout of its windows (`:help
--- winlayout()`), each window named after what it shows, with its last error
--- message, and exits with code 3. The keys are waited for at most twice
--- `RESULT_LIMIT_MS` from the start, and the exit at most
--- `child.exit_limit_ms` after them, so that a child that never gets there is
--- stopped and reported with exit code 124 (`:help SystemObj:wait()`), never
--- left to hang the spec. How long the exit took is read by this Neovim's
--- clock, from when that first line arrives to when the child exits:
--- `uv.hrtime()` counts from an arbitrary time in the past (`:help
--- uv.hrtime()`), so the child's clock is not compared with it. Started
--- with `-S`, not `-l`, which exits once its script ends (`:help -S`,
--- `:help -l`).
---@param child JsonlChildNeovim
---@return JsonlChildNeovimRun
local function run_in_a_child_neovim(child)
  local child_script = [[
local _J = dofile(os.getenv("JSONL_FIXTURES"))
local records_path = os.getenv("JSONL_RECORDS")
local file_window =
  _J.open_jsonl_file(vim.fn.readfile(records_path), tonumber(os.getenv("JSONL_CURSOR_RECORD")), records_path)
local file_buffer = vim.api.nvim_win_get_buf(file_window)
local requests = _J.count_worker_requests()
local preview_window = os.getenv("JSONL_OPENED_IN_FULL_FORM") == "yes" and _J.open_preview_in_full_form()
  or _J.open_preview()
local preview_buffer = vim.api.nvim_win_get_buf(preview_window)
if os.getenv("JSONL_TYPED_WHILE_FORMATTING") ~= "yes" and not vim.wait(_J.RESULT_LIMIT_MS, function()
  return _J.has_winbar(preview_window)
end, 10) then
  io.stderr:write("the preview showed no record\n")
  vim.cmd("cquit 4")
end
assert(load(os.getenv("JSONL_SETUP")))(file_window, file_buffer, _J)
vim.schedule(function()
  io.stdout:write(vim.json.encode({
    started = requests.started,
    returned = requests.returned,
    title = _J.title_in_winbar(preview_window),
  }) .. "\n")
  io.stdout:flush()
  _J.type_keys(os.getenv("JSONL_KEYS"))
  _J.run_scheduled_callbacks()
  local function named(layout)
    if layout[1] == "leaf" then
      local buffer = vim.api.nvim_win_get_buf(layout[2])
      return { "leaf", buffer == file_buffer and "file" or buffer == preview_buffer and "preview" or "other" }
    end
    local children = {}
    for index, child in ipairs(layout[2]) do
      children[index] = named(child)
    end
    return { layout[1], children }
  end
  io.stdout:write(vim.json.encode({ layout = named(vim.fn.winlayout()), errmsg = vim.v.errmsg }) .. "\n")
  io.stdout:flush()
  vim.cmd("cquit 3")
end)
]]
  local records = child.records or { '{"id":1}', '{"id":2}' }
  local directory, script, env = write_child_neovim_files(child_script, records)
  env.JSONL_CURSOR_RECORD = child.cursor_record or #records
  env.JSONL_OPENED_IN_FULL_FORM = child.is_opened_in_full_form and "yes" or "no"
  env.JSONL_TYPED_WHILE_FORMATTING = child.typed_while_formatting and "yes" or "no"
  env.JSONL_SETUP = child.setup or ""
  env.JSONL_KEYS = child.keys
  ---@type string[]
  local output = {}
  ---@type integer?
  local keys_typed_at
  ---@type integer?
  local exited_at
  local process = vim.system(
    { vim.v.progpath, "--headless", "-u", "NONE", "-i", "NONE", "-n", "-S", script },
    {
      text = true,
      -- Added to this Neovim's environment (`:help vim.system()`), so the
      -- child sees the same config directory.
      env = env,
      -- Read as it arrives, to note the moment of the first line; the result
      -- then holds no output of its own (`:help vim.SystemCompleted`).
      ---@param _ string?
      ---@param data string?
      stdout = function(_, data)
        if data then
          output[#output + 1] = data
          if not keys_typed_at and data:find("\n", 1, true) then
            keys_typed_at = vim.uv.hrtime()
          end
        end
      end,
    },
    ---@param _ vim.SystemCompleted
    function(_)
      exited_at = vim.uv.hrtime()
    end
  )
  vim.wait(2 * _J.RESULT_LIMIT_MS, function()
    return keys_typed_at ~= nil or exited_at ~= nil
  end, 10)
  local result = process:wait(child.exit_limit_ms or _J.RESULT_LIMIT_MS)
  vim.fn.delete(directory, "rf")
  local milliseconds_after_the_keys = keys_typed_at and exited_at and (exited_at - keys_typed_at) / 1e6
  local lines = vim.split(table.concat(output), "\n", { trimempty = true })
  local details = (
    "(0: Neovim quit; 3: Neovim stayed open, its windows in the output; 4: the preview showed no record; "
    .. "124: still running at the limit; %s; ended by signal %d, 0 when none; output %q, error output %q)"
  ):format(
    milliseconds_after_the_keys and ("exited %d ms after the keys"):format(math.floor(milliseconds_after_the_keys))
      or "the keys not typed, or no exit seen",
    result.signal,
    table.concat(output),
    result.stderr or ""
  )
  return {
    code = result.code,
    signal = result.signal,
    stderr = result.stderr or "",
    before_the_keys = lines[1] and vim.json.decode(lines[1]),
    after_the_keys = lines[2] and vim.json.decode(lines[2]),
    milliseconds_after_the_keys = milliseconds_after_the_keys,
    details = details,
  }
end

---@class JsonlQuitRoute
---@field moment string where the quit is typed, for the failure messages
---@field records string[] the records of the JSONL file the child opens
---@field cursor_record integer the record the cursor is on when the preview is opened
---@field is_opened_in_full_form? boolean the preview is opened with `<leader>jR` instead of with `<leader>jr`; with `<leader>jr` when not given
---@field typed_while_formatting boolean the quit is typed while the record is being formatted, instead of once its title is shown
---@field exit_limit_ms integer how long after the keys the child is given to exit
---@field requests_returned integer the worker requests returned when the keys are typed
---@field title? string its preview's title when the keys are typed; not checked when not given

--- For each of `routes`, types `:q<CR>`, then `:qa<CR>`, in a child Neovim
--- holding only the JSONL file and its preview, and asserts that each ends
--- it with exit code 0, by no signal, within `route.exit_limit_ms` of the
--- keys, with nothing on its error output but the command typed, and that
--- one worker request had been started when the keys were typed.
---@param routes JsonlQuitRoute[]
local function assert_quit_ends_neovim_cleanly(routes)
  for _, route in ipairs(routes) do
    for _, keys in ipairs({ ":q<CR>", ":qa<CR>" }) do
      local moment = route.moment .. " " .. keys
      local run = run_in_a_child_neovim({
        records = route.records,
        cursor_record = route.cursor_record,
        is_opened_in_full_form = route.is_opened_in_full_form,
        typed_while_formatting = route.typed_while_formatting,
        keys = keys,
        exit_limit_ms = route.exit_limit_ms,
      })

      assert_eq(run.code, 0, moment .. " exit code " .. run.details .. ":")
      assert_eq(run.signal, 0, moment .. " signal that ended Neovim " .. run.details .. ":")
      local before_the_keys = run.before_the_keys
      assert_eq(before_the_keys and before_the_keys.started, 1, moment .. " requests started when the keys were typed:")
      assert_eq(
        before_the_keys and before_the_keys.returned,
        route.requests_returned,
        moment .. " requests returned when the keys were typed:"
      )
      if route.title then
        assert_eq(before_the_keys and before_the_keys.title, route.title, moment .. " title when the keys were typed:")
      end
      _H.assert_true(
        (run.milliseconds_after_the_keys or math.huge) <= route.exit_limit_ms,
        ("%s exited within %d ms of the keys %s:"):format(moment, route.exit_limit_ms, run.details)
      )
      -- Headless, the command line typed is echoed there, and so is any
      -- error or warning on the way out: a raise in an autocommand is
      -- reported there, and the quit still ends Neovim with exit code 0.
      assert_eq(run.stderr, (keys:gsub("<CR>$", "")), moment .. " error output:")
    end
  end
end

test("<leader>jr on the second of three records adds exactly one window, directly to the right of the file's window", function()
  local records = { '{"id":1}', '{"name":"second","tags":["a","b"]}', '{"id":3}' }
  local file_window = open_jsonl_file(records, 2)
  local window_count_before = #vim.api.nvim_list_wins()

  local preview_window = open_preview()

  assert_eq(#vim.api.nvim_list_wins(), window_count_before + 1, "window count:")
  assert_preview_beside_the_file(file_window, preview_window, "after the key,")
  wait_for_preview_lines(preview_window, formatted_lines(records[2]))
end)

test("the preview shows the record under the cursor with its keys in order and its numbers as written", function()
  open_jsonl_file({ '{"id":1}', '{"b":1.0,"a":[1e3,12345678901234567890]}', '{"id":3}' }, 2)

  local preview_window = open_preview()

  wait_for_preview_lines(
    preview_window,
    { "{", '  "b": 1.0,', '  "a": [', "    1e3,", "    12345678901234567890", "  ]", "}" }
  )
end)

test("after <leader>jr focus stays in the file's window, on the same record and column, in Normal mode, and still does once the preview shows the record", function()
  local records = { '{"id":1}', '{"name":"second","tags":["a","b"]}', '{"id":3}' }
  local file_window = open_jsonl_file(records, 2)
  local file_buffer = vim.api.nvim_win_get_buf(file_window)
  put_the_cursor_in_column_5_of_record_2(file_window)

  local preview_window = open_preview()

  -- Before the wait: were focus in the preview, the preview would show another
  -- record and the wait would fail first, with a message about its lines.
  assert_focus_in_the_file(file_window, file_buffer, { 2, 5 }, "after the key,")
  wait_for_preview_lines(preview_window, formatted_lines(records[2]))
  assert_focus_in_the_file(file_window, file_buffer, { 2, 5 }, "after the result,")
end)

test("a motion typed directly after <leader>jr moves the cursor in the file, not in the preview", function()
  local file_window = open_jsonl_file({ '{"id":1}', '{"id":2}', '{"id":3}' }, 2)

  open_preview()
  -- Typed at once, before the result can arrive.
  type_keys("j")

  assert_eq(vim.api.nvim_get_current_win(), file_window, "current window:")
  assert_deep_eq(vim.api.nvim_win_get_cursor(file_window), { 3, 0 }, "cursor in the file:")
end)

test("with the preview open, <leader>jr in the file closes it: the windows are the ones from before it opened, focus stays in the file on the same record and column, and no error is reported", function()
  local records = { '{"id":1}', '{"name":"second","tags":["a","b"]}', '{"id":3}' }
  local file_window = open_jsonl_file(records, 2)
  local file_buffer = vim.api.nvim_win_get_buf(file_window)
  put_the_cursor_in_column_5_of_record_2(file_window)
  local layout_before = vim.fn.winlayout()
  -- Closed once the result is in: closing while a request runs is another case.
  wait_for_preview_lines(open_preview(), formatted_lines(records[2]))
  vim.v.errmsg = ""

  type_keys("<leader>jr")

  assert_deep_eq(vim.fn.winlayout(), layout_before, "layout:")
  assert_focus_in_the_file(file_window, file_buffer, { 2, 5 }, "after closing,")
  -- An error in a mapping is reported, not raised (`:help v:errmsg`).
  assert_eq(vim.v.errmsg, "", "error message:")
end)

test("a third <leader>jr opens a preview again, showing the record the cursor is on now, not the one shown before", function()
  local records = { '{"id":1}', '{"name":"second"}', '{"id":3}' }
  local file_window = open_file_with_preview_shown(records, 2)
  type_keys("<leader>jr")
  vim.api.nvim_win_set_cursor(file_window, { 3, 0 })

  local preview_window = open_preview()

  assert_preview_beside_the_file(file_window, preview_window, "after the key,")
  wait_for_preview_lines(preview_window, formatted_lines(records[3]))
end)

test("after <leader>jr closed the preview, moving to another record opens no window and reports no error", function()
  local records = { '{"id":1}', '{"id":2}', '{"id":3}' }
  local file_window = open_file_with_preview_shown(records, 1)
  type_keys("<leader>jr")
  vim.v.errmsg = ""

  move_in_the_file("j")
  -- Lets whatever the move scheduled run before the windows are read.
  _J.run_scheduled_callbacks()

  assert_deep_eq(vim.fn.winlayout(), { "leaf", file_window }, "layout:")
  assert_deep_eq(vim.api.nvim_win_get_cursor(file_window), { 2, 0 }, "cursor in the file:")
  assert_eq(vim.v.errmsg, "", "error message:")
end)

test("in a JSONL buffer the description of <leader>jr says it toggles the record preview", function()
  open_jsonl_file({ '{"id":1}' }, 1)

  assert_eq(
    vim.fn.maparg("<leader>jr", "n", false, true).desc,
    "JSONL: toggle the record preview of the record under the cursor",
    "description:"
  )
end)

test("a record holding an array of 5 items more than the formatter's default limit shows that many items and then the marker line `… 5 more items`", function()
  local shown_items = json_formatter.DEFAULT_LIMITS.array_items
  local record = _J.json_array_of_numbers(shown_items + 5)
  ---@type string[]
  local expected = { "[" }
  for number = 1, shown_items do
    expected[#expected + 1] = "  " .. number .. ","
  end
  vim.list_extend(expected, { "  … 5 more items", "]" })
  open_jsonl_file({ '{"id":1}', record }, 2)

  local preview_window = open_preview()

  wait_for_preview_lines(preview_window, expected)
  assert_deep_eq(formatted_lines(record), expected, "the formatter's lines with its default limits:")
end)

test("a record holding a string of 500 characters more than the formatter's default limit shows that many and the marker `… 500 more characters` on the same line", function()
  local shown_characters = json_formatter.DEFAULT_LIMITS.string_characters
  local record = '{"text":"' .. ("a"):rep(shown_characters + 500) .. '"}'
  local expected = { "{", '  "text": "' .. ("a"):rep(shown_characters) .. '"  … 500 more characters', "}" }
  open_jsonl_file({ '{"id":1}', record }, 2)

  local preview_window = open_preview()

  wait_for_preview_lines(preview_window, expected)
  assert_deep_eq(formatted_lines(record), expected, "the formatter's lines with its default limits:")
end)

test("a record with nothing longer than the formatter's default limits is shown whole, with no marker", function()
  local record = record_at_the_limits()
  open_jsonl_file({ '{"id":1}', record }, 2)

  local preview_window = open_preview()

  wait_for_preview_lines(preview_window, formatted_lines(record))
  -- With no limits the formatter shows everything, so these lines are the
  -- record whole, with no marker.
  assert_deep_eq(formatted_lines(record), full_lines(record), "the record whole:")
end)

test("on a record of several megabytes, <leader>jr returns with the preview's window open and the record not yet in it, the record's lines arrive later, and the main thread neither decodes nor formats it", function()
  local record = record_of_several_megabytes()
  local expected = formatted_lines(record)
  local file_window = open_jsonl_file({ record, '{"id":2}' }, 1)
  ---@type integer, any[], string[]
  local preview_window, layout_after_key, lines_after_key

  local counts = count_main_thread_json_work(function()
    preview_window = open_preview()
    -- Read at once: nothing lets a result in before these reads.
    layout_after_key = vim.fn.winlayout()
    lines_after_key = first_two_lines(preview_window)
    wait_for_many_preview_lines(preview_window, expected)
  end)

  assert_deep_eq(layout_after_key, { "row", { { "leaf", file_window }, { "leaf", preview_window } } }, "layout after the key:")
  assert_deep_eq(lines_after_key, { "" }, "preview lines after the key:")
  assert_no_main_thread_json_work(counts)
end)

test("a motion made in the file while a record of several megabytes is being formatted has moved the cursor before the preview shows the record", function()
  local record = record_of_several_megabytes()
  local expected = formatted_lines(record)
  local file_window = open_jsonl_file({ record, '{"id":2}' }, 1)
  local preview_window = open_preview()

  -- Sideways, so that the record under the cursor stays the one requested.
  type_keys("l")

  assert_eq(vim.api.nvim_get_current_win(), file_window, "current window:")
  assert_deep_eq(vim.api.nvim_win_get_cursor(file_window), { 1, 1 }, "cursor in the file:")
  assert_deep_eq(first_two_lines(preview_window), { "" }, "preview lines after the motion:")
  wait_for_many_preview_lines(preview_window, expected)
end)

test("a small record takes the same path: it is not in the preview when <leader>jr returns, and the main thread neither decodes nor formats it", function()
  local records = { '{"id":1}', '{"name":"second","tags":["a","b"]}' }
  local expected = formatted_lines(records[2])
  open_jsonl_file(records, 2)
  ---@type string[]
  local lines_after_key

  local counts = count_main_thread_json_work(function()
    local preview_window = open_preview()
    lines_after_key = first_two_lines(preview_window)
    wait_for_preview_lines(preview_window, expected)
  end)

  assert_deep_eq(lines_after_key, { "" }, "preview lines after the key:")
  assert_no_main_thread_json_work(counts)
end)

test("with the preview open on record 1, moving the cursor to record 3 shows record 3, and moving back to record 1 shows record 1 again, in the same window, with focus in the file", function()
  local records = { '{"id":1}', '{"name":"second"}', '{"id":3,"tags":["a","b"]}' }
  local file_window, file_buffer, preview_window = open_file_with_preview_shown(records, 1)

  move_in_the_file("2j")

  wait_for_preview_lines(preview_window, formatted_lines(records[3]))
  assert_preview_beside_the_file(file_window, preview_window, "on record 3,")
  assert_focus_in_the_file(file_window, file_buffer, { 3, 0 }, "on record 3,")

  -- Only after record 3 was shown, so that record 1 is shown again, not still.
  move_in_the_file("2k")

  wait_for_preview_lines(preview_window, formatted_lines(records[1]))
  assert_preview_beside_the_file(file_window, preview_window, "back on record 1,")
  assert_focus_in_the_file(file_window, file_buffer, { 1, 0 }, "back on record 1,")
end)

test("a jump with G, gg or a search is followed as a move to the next record is", function()
  local records = { '{"id":1}', '{"id":2}', '{"id":3,"name":"third"}', '{"id":4}' }
  local file_window, file_buffer, preview_window = open_file_with_preview_shown(records, 2)
  ---@type { keys: string, record_number: integer, cursor: integer[] }[]
  local jumps = {
    { keys = "G", record_number = 4, cursor = { 4, 0 } },
    { keys = "gg", record_number = 1, cursor = { 1, 0 } },
    { keys = '/"third"<CR>', record_number = 3, cursor = { 3, 15 } },
  }

  for _, jump in ipairs(jumps) do
    move_in_the_file(jump.keys)

    wait_for_preview_lines(preview_window, formatted_lines(records[jump.record_number]))
    assert_preview_beside_the_file(file_window, preview_window, "after " .. jump.keys .. ",")
    assert_focus_in_the_file(file_window, file_buffer, jump.cursor, "after " .. jump.keys .. ",")
  end
end)

test("moving to another record in Insert mode is followed while still in Insert mode", function()
  local records = { '{"id":1}', '{"id":2}', '{"id":3,"name":"third"}' }
  local file_window, file_buffer, preview_window = open_file_with_preview_shown(records, 1)
  -- A preview that followed only on leaving Insert mode would not show
  -- record 3 yet.
  wait_for_preview_lines_in_insert_mode(
    file_buffer,
    "i<Down><Down>",
    "CursorMovedI",
    preview_window,
    formatted_lines(records[3])
  )
  assert_preview_beside_the_file(file_window, preview_window, "after leaving Insert mode,")
  assert_focus_in_the_file(file_window, file_buffer, { 3, 0 }, "after leaving Insert mode,")
end)

test("a cursor moved in the file while the preview's window had focus is followed on the way back to the file", function()
  local records = { '{"id":1}', '{"id":2}', '{"id":3,"name":"third"}', '{"id":4}' }
  local file_window, file_buffer, preview_window = open_file_with_preview_shown(records, 1)
  enter_the_preview(preview_window)
  vim.api.nvim_win_set_cursor(file_window, { 3, 0 })

  -- No event is sent: entering a window sends `WinEnter` and `BufEnter` by
  -- itself, also in script mode.
  type_keys("<C-w>h")

  wait_for_preview_lines(preview_window, formatted_lines(records[3]))
  assert_preview_beside_the_file(file_window, preview_window, "back in the file,")
  assert_focus_in_the_file(file_window, file_buffer, { 3, 0 }, "back in the file,")
end)

test("moving through 30 records without waiting between the moves, the preview shows the last record once every request has returned, and its buffer was written once", function()
  ---@type string[]
  local records = {}
  for number = 1, 30 do
    records[number] = ('{"id":%d,"name":"record %d"}'):format(number, number)
  end
  local file_window, file_buffer, preview_window = open_file_with_preview_shown(records, 1)
  local preview_buffer = vim.api.nvim_win_get_buf(preview_window)
  local change_count_before = vim.api.nvim_buf_get_changedtick(preview_buffer)

  local requests = _J.count_worker_requests_during(function()
    for _ = 2, 30 do
      move_in_the_file("j")
    end
  end)
  _J.wait_for_every_request_to_return(requests)

  assert_eq(requests.started, 29, "requests started:")
  assert_deep_eq(
    vim.api.nvim_buf_get_lines(preview_buffer, 0, -1, false),
    formatted_lines(records[30]),
    "preview lines once every request has returned:"
  )
  assert_eq(
    vim.api.nvim_buf_get_changedtick(preview_buffer),
    change_count_before + 1,
    "change count of the preview's buffer once every request has returned:"
  )
  assert_preview_beside_the_file(file_window, preview_window, "on record 30,")
  assert_focus_in_the_file(file_window, file_buffer, { 30, 0 }, "on record 30,")
end)

test("passing over a record of several megabytes onto a small one, the small one's result arrives first and is shown, and the large one's, arriving afterwards, changes nothing", function()
  local records = { '{"id":1}', record_of_several_megabytes(), '{"id":3,"name":"third"}' }
  local expected = formatted_lines(records[3])
  local _, _, preview_window = open_file_with_preview_shown(records, 1)

  -- Two moves, each with its event, so that the large record is requested
  -- too.
  local requests = _J.count_worker_requests_during(function()
    move_in_the_file("j")
    move_in_the_file("j")
  end)
  wait_for_preview_lines(preview_window, expected)
  assert_the_late_result_writes_nothing(preview_window, requests, "on the small record,")
end)

test("with the preview scrolled to the end of a record longer than its window, moving to another record shows that record from its first line, with the preview's cursor on it, and a shorter record raises no error", function()
  -- Record 2 is longer than record 1, so that the old scroll position fits
  -- in it; record 3 is shorter than that position.
  local records = { json_object_of_members(100), json_object_of_members(200), '{"id":3}' }
  local file_window, file_buffer, preview_window = open_file_with_preview_shown(records, 1)

  for record_number = 2, 3 do
    local from = record_number - 1
    local moment = ("from record %d to record %d,"):format(from, record_number)
    scroll_the_preview_to_its_end(preview_window, #formatted_lines(records[from]), moment)
    vim.v.errmsg = ""

    move_in_the_file("j")

    wait_for_preview_lines(preview_window, formatted_lines(records[record_number]))
    assert_eq(vim.fn.getwininfo(preview_window)[1].topline, 1, moment .. " first line the preview shows:")
    assert_deep_eq(vim.api.nvim_win_get_cursor(preview_window), { 1, 0 }, moment .. " preview cursor:")
    assert_eq(vim.v.errmsg, "", moment .. " error message:")
    assert_preview_beside_the_file(file_window, preview_window, moment)
    assert_focus_in_the_file(file_window, file_buffer, { record_number, 0 }, moment)
  end
end)

test("with the preview open, a change made in Normal mode to the record under the cursor shows the changed record, and undoing it shows the record as it was, with the file on disk unchanged and focus in the file", function()
  local records = { '{"id":1}', '{"id":2,"name":"second"}', '{"id":3}' }
  local file_window, file_buffer, preview_window = open_file_with_preview_shown(records, 2)
  local path = vim.api.nvim_buf_get_name(file_buffer)
  -- On the `2` of `"id":2`.
  vim.api.nvim_win_set_cursor(file_window, { 2, 6 })
  vim.v.errmsg = ""

  edit_in_the_file("r7")

  wait_for_preview_lines(preview_window, formatted_lines('{"id":7,"name":"second"}'))
  assert_preview_beside_the_file(file_window, preview_window, "after the change,")
  assert_focus_in_the_file(file_window, file_buffer, { 2, 6 }, "after the change,")
  _H.assert_true(vim.bo[file_buffer].modified, "after the change, the file's buffer is modified:")
  assert_deep_eq(vim.fn.readfile(path), records, "after the change, the records of the file on disk:")

  -- Undone back to the file as saved, the buffer is no longer modified, as
  -- in Vim, so that is not asserted here.
  edit_in_the_file("u")

  wait_for_preview_lines(preview_window, formatted_lines(records[2]))
  assert_preview_beside_the_file(file_window, preview_window, "after the undo,")
  assert_focus_in_the_file(file_window, file_buffer, { 2, 6 }, "after the undo,")
  assert_deep_eq(vim.fn.readfile(path), records, "after the undo, the records of the file on disk:")
  assert_eq(vim.v.errmsg, "", "error message:")
end)

test("text typed into the record under the cursor in Insert mode is shown while still in Insert mode, with the file on disk unchanged and the file's buffer modified", function()
  local records = { '{"id":1}', '{"id":2,"name":"second"}', '{"id":3}' }
  local file_window, file_buffer, preview_window = open_file_with_preview_shown(records, 2)
  local path = vim.api.nvim_buf_get_name(file_buffer)
  -- On the `2` of `"id":2`, so that `a8` makes it `28`.
  vim.api.nvim_win_set_cursor(file_window, { 2, 6 })
  vim.v.errmsg = ""

  local seen = wait_for_preview_lines_in_insert_mode(
    file_buffer,
    "a8",
    "TextChangedI",
    preview_window,
    formatted_lines('{"id":28,"name":"second"}')
  )

  assert_eq(seen.window, file_window, "in Insert mode, current window:")
  assert_deep_eq(seen.cursor, { 2, 8 }, "in Insert mode, cursor:")
  assert_preview_beside_the_file(file_window, preview_window, "after leaving Insert mode,")
  assert_focus_in_the_file(file_window, file_buffer, { 2, 7 }, "after leaving Insert mode,")
  _H.assert_true(vim.bo[file_buffer].modified, "after leaving Insert mode, the file's buffer is modified:")
  assert_deep_eq(vim.fn.readfile(path), records, "after leaving Insert mode, the records of the file on disk:")
  assert_eq(vim.v.errmsg, "", "error message:")
end)

test('on the record `{"a": 1,` the preview\'s body is the decoder\'s message for that text, never the record re-indented, and nothing is raised or printed', function()
  local record = '{"a": 1,'
  local message = decoder_message(record)
  _H.assert_false(
    _H.deep_equal(formatted_lines(record), { message }),
    "the formatter would show the record re-indented, not the message:"
  )
  open_jsonl_file({ '{"id":1}', record, '{"id":3}' }, 2)
  forget_errors_and_messages()

  local preview_window = open_preview()

  wait_for_preview_lines(preview_window, { message })
  assert_nothing_raised_or_printed()
end)

test('the records `{"a":1} trailing` and `{"a":1}{"b":2}` each show their own decoder\'s message, and the valid records of the same file are shown formatted', function()
  local records = { '{"id":1}', '{"a":1} trailing', '{"a":1}{"b":2}', '{"id":4,"tags":["a"]}' }
  ---@type table<integer, string> the decoder's message, by record number
  local messages = { [2] = decoder_message(records[2]), [3] = decoder_message(records[3]) }
  _H.assert_true(messages[2] ~= messages[3], "the decoder gives the two records different messages:")
  local _, _, preview_window = open_file_with_preview_shown(records, 1)
  forget_errors_and_messages()

  for record_number = 2, 3 do
    move_in_the_file("j")
    wait_for_preview_lines(preview_window, { messages[record_number] })
  end
  move_in_the_file("j")

  wait_for_preview_lines(preview_window, formatted_lines(records[4]))
  assert_nothing_raised_or_printed()
end)

test("<leader>jr on the empty record that ends the file, and a move onto an empty record between two records or onto a record of only spaces and tabs, show one empty line as the preview's body, start no request, and raise or print nothing", function()
  local records = { '{"id":1}', "", '{"id":3}', " \t \t", '{"id":5}', "" }
  open_jsonl_file(records, 6)
  forget_errors_and_messages()
  ---@type integer
  local preview_window

  local requests = _J.count_worker_requests_during(function()
    preview_window = open_preview()
  end)

  -- A preview that has shown nothing yet is one empty line too: the count,
  -- taken once every request has returned, tells it from the blank record.
  _J.wait_for_every_request_to_return(requests)
  assert_eq(requests.started, 0, "requests started by <leader>jr on record 6:")
  wait_for_preview_lines(preview_window, { "" })
  for _, record_number in ipairs({ 2, 4, 6 }) do
    move_in_the_file(("%dG"):format(record_number - 1))
    wait_for_preview_lines(preview_window, formatted_lines(records[record_number - 1]))

    requests = _J.count_worker_requests_during(function()
      move_in_the_file("j")
    end)

    wait_for_preview_lines(preview_window, { "" })
    _J.wait_for_every_request_to_return(requests)
    assert_eq(requests.started, 0, ("requests started by the move onto record %d:"):format(record_number))
  end
  assert_nothing_raised_or_printed()
end)

test("after a move onto an empty record before the result of the record passed over has arrived, the preview stays one empty line once that result arrives", function()
  local records = { '{"id":1}', '{"id":2,"name":"second"}', "" }
  local _, _, preview_window = open_file_with_preview_shown(records, 1)
  local preview_buffer = vim.api.nvim_win_get_buf(preview_window)

  local requests = _J.count_worker_requests_during(function()
    move_in_the_file("j")
    move_in_the_file("j")
  end)

  wait_for_preview_lines(preview_window, { "" })
  local change_count_when_shown = vim.api.nvim_buf_get_changedtick(preview_buffer)
  -- A result is written only inside `vim.wait()`, so record 2's arrives after
  -- the empty line was shown.
  _J.wait_for_every_request_to_return(requests)
  assert_eq(requests.started, 1, "requests started, for record 2 only:")
  assert_deep_eq(vim.api.nvim_buf_get_lines(preview_buffer, 0, -1, false), { "" }, "preview lines:")
  assert_eq(
    vim.api.nvim_buf_get_changedtick(preview_buffer),
    change_count_when_shown,
    "preview's change count once the result of record 2 arrived:"
  )
end)

test("once the preview's buffer is wiped out, a move onto an empty record raises and prints nothing", function()
  local records = { '{"id":1}', "", '{"id":3}' }
  local file_window, _, preview_window = open_file_with_preview_shown(records, 1)
  vim.cmd.bwipeout(vim.api.nvim_win_get_buf(preview_window))
  forget_errors_and_messages()

  -- The empty line is written at once, inside the move's autocommand, not in
  -- a scheduled callback; only that write can find the buffer gone.
  move_in_the_file("j")
  _J.run_scheduled_callbacks()

  assert_deep_eq(vim.api.nvim_win_get_cursor(file_window), { 2, 0 }, "cursor in the file:")
  assert_nothing_raised_or_printed()
end)

test("the preview's title, the winbar of its window, is `record 2 of 3` on the second of three records and `record 3 of 3` on the third, and the file's window has no winbar", function()
  local records = { '{"id":1}', '{"id":2,"name":"second"}', '{"id":3}' }
  for _, record_number in ipairs({ 2, 3 }) do
    local file_window, _, preview_window = open_file_with_preview_shown(records, record_number)

    local moment = ("on record %d,"):format(record_number)
    assert_eq(record_and_count_in_title(preview_window), ("record %d of 3"):format(record_number), moment .. " title:")
    _H.assert_false(has_winbar(file_window), moment .. " the file's window has a winbar:")
  end
end)

test("the count in the title is the file's number of lines, blank records included", function()
  local records = { '{"id":1}', "", '{"id":3}', " \t", "" }
  local _, file_buffer, preview_window = open_file_with_preview_shown(records, 1)

  assert_eq(vim.api.nvim_buf_line_count(file_buffer), 5, "lines of the file's buffer:")
  assert_eq(record_and_count_in_title(preview_window), "record 1 of 5", "title:")
end)

test("until the first result arrives the preview shows neither the record nor a title, and after a move the title names the record shown until the next record's lines arrive", function()
  local records = { '{"id":1}', '{"id":2,"name":"second"}', '{"id":3}' }
  open_jsonl_file(records, 2)

  -- A result is written only inside `vim.wait()`, so none has arrived yet.
  local preview_window = open_preview()

  assert_deep_eq(first_two_lines(preview_window), { "" }, "right after <leader>jr, preview lines:")
  _H.assert_false(has_winbar(preview_window), "right after <leader>jr, the preview's window has a winbar:")
  wait_for_preview_lines(preview_window, formatted_lines(records[2]))
  assert_eq(record_and_count_in_title(preview_window), "record 2 of 3", "once record 2 is shown, title:")

  move_in_the_file("j")

  assert_deep_eq(
    first_two_lines(preview_window),
    vim.list_slice(formatted_lines(records[2]), 1, 2),
    "right after the move, preview lines:"
  )
  assert_eq(record_and_count_in_title(preview_window), "record 2 of 3", "right after the move, title:")
  wait_for_preview_lines(preview_window, formatted_lines(records[3]))
  assert_eq(record_and_count_in_title(preview_window), "record 3 of 3", "once record 3 is shown, title:")
end)

test("a record of 100 bytes has the title `record 2 of 2 · 100 B`: its number and the count, then its size after ` · `", function()
  local _, _, preview_window = open_file_with_preview_shown({ '{"id":1}', record_of_bytes(100) }, 2)

  assert_eq(title_in_winbar(preview_window), "record 2 of 2 · 100 B", "title:")
end)

test("records of 1,023, 1,024, 3,000 and 3,500 bytes have the sizes `1023 B`, `1 KB`, `3 KB` and `3 KB` in their titles", function()
  ---@type { byte_count: integer, size: string }[]
  local sizes = {
    { byte_count = 1023, size = "1023 B" },
    { byte_count = 1024, size = "1 KB" },
    { byte_count = 3000, size = "3 KB" },
    { byte_count = 3500, size = "3 KB" },
  }
  for _, expected in ipairs(sizes) do
    local _, _, preview_window = open_file_with_preview_shown({ '{"id":1}', record_of_bytes(expected.byte_count) }, 2)

    assert_eq(
      title_in_winbar(preview_window),
      "record 2 of 2 · " .. expected.size,
      ("on a record of %d bytes, title:"):format(expected.byte_count)
    )
  end
end)

test("a record of about 3.9 MB, trimmed to three lines in the preview, has its own size `3.9 MB` in its title, not the preview's", function()
  local record = record_of_3_9_megabytes_trimmed_to_three_lines()
  local _, _, preview_window = open_file_with_preview_shown({ '{"id":1}', record }, 2)

  assert_deep_eq(
    vim.list_slice(title_parts(preview_window), 1, 2),
    { "record 2 of 2", "3.9 MB" },
    "record and count, and size, in the title:"
  )
end)

test("a record of multi-byte text has its length in bytes, not in characters, in its title", function()
  local record = '{"t":"' .. ("€"):rep(300) .. '"}'
  assert_eq(#record, 908, "bytes of the record:")
  assert_eq(vim.fn.strchars(record), 308, "characters of the record:")
  local _, _, preview_window = open_file_with_preview_shown({ '{"id":1}', record }, 2)

  assert_eq(title_in_winbar(preview_window), "record 2 of 2 · 908 B", "title:")
end)

test("a record with one long array and nothing else long has the title `record 2 of 2 · 67 B · trimmed in 1 place`, the trimmed part last, and the main thread neither decodes nor formats it", function()
  local record = record_trimmed_in_one_place()
  local expected = formatted_lines(record)
  open_jsonl_file({ '{"id":1}', record }, 2)
  ---@type integer
  local preview_window

  local counts = count_main_thread_json_work(function()
    preview_window = open_preview()
    wait_for_preview_lines(preview_window, expected)
  end)

  assert_eq(title_in_winbar(preview_window), "record 2 of 2 · 67 B · trimmed in 1 place", "title:")
  assert_no_main_thread_json_work(counts)
end)

test("a record trimmed in 14 places, 7 arrays and 7 strings, has the title ending in `· trimmed in 14 places`, and a move to a record with nothing longer than the limits leaves no trimmed part", function()
  local limits = json_formatter.DEFAULT_LIMITS
  ---@type string[]
  local members = {}
  for number = 1, 7 do
    members[#members + 1] = ('"a%d":%s'):format(number, _J.json_array_of_numbers(limits.array_items + 1))
    members[#members + 1] = ('"s%d":"%s"'):format(number, ("x"):rep(limits.string_characters + 1))
  end
  local trimmed_in_14_places = "{" .. table.concat(members, ",") .. "}"
  local at_the_limits = record_at_the_limits()
  assert_eq(trimmed_places(trimmed_in_14_places), 14, "places trimmed in record 2:")
  assert_eq(trimmed_places(at_the_limits), 0, "places trimmed in record 1:")
  open_jsonl_file({ at_the_limits, trimmed_in_14_places }, 2)
  local preview_window = open_preview()
  wait_for_many_preview_lines(preview_window, formatted_lines(trimmed_in_14_places))

  assert_eq(title_in_winbar(preview_window), "record 2 of 2 · 14 KB · trimmed in 14 places", "on record 2, title:")

  move_in_the_file("k")

  wait_for_many_preview_lines(preview_window, formatted_lines(at_the_limits))
  assert_eq(title_in_winbar(preview_window), "record 1 of 2 · 2 KB", "after the move to record 1, title:")
end)

test('on the record `{"a": 1,` the title is `record 2 of 3 · 8 B · not valid JSON`, opened on it and after a move back onto it, and the title of the valid record between has no such part, also right after the move away from it', function()
  local records = { '{"id":1}', '{"a": 1,', '{"id":3,"name":"third"}' }
  local message = decoder_message(records[2])
  assert_eq(#records[3], 23, "bytes of record 3:")
  open_jsonl_file(records, 2)

  local preview_window = open_preview()

  wait_for_preview_lines(preview_window, { message })
  assert_eq(title_in_winbar(preview_window), "record 2 of 3 · 8 B · not valid JSON", "opened on record 2, title:")

  move_in_the_file("j")

  wait_for_preview_lines(preview_window, formatted_lines(records[3]))
  assert_eq(title_in_winbar(preview_window), "record 3 of 3 · 23 B", "after the move to record 3, title:")

  move_in_the_file("k")

  assert_deep_eq(
    first_two_lines(preview_window),
    vim.list_slice(formatted_lines(records[3]), 1, 2),
    "right after the move back to record 2, preview lines:"
  )
  assert_eq(title_in_winbar(preview_window), "record 3 of 3 · 23 B", "right after the move back to record 2, title:")
  wait_for_preview_lines(preview_window, { message })
  assert_eq(
    title_in_winbar(preview_window),
    "record 2 of 3 · 8 B · not valid JSON",
    "once record 2 is shown again, title:"
  )
end)

test("a record that is not valid JSON but that the formatter would trim has no trimmed part in its title, also after a move from a trimmed record", function()
  local trimmed = record_trimmed_in_one_place()
  local invalid = trimmed .. " x"
  assert_eq(trimmed_places(invalid), 1, "places the formatter would trim in record 2:")
  local _, _, preview_window = open_file_with_preview_shown({ trimmed, invalid }, 1)
  assert_eq(title_in_winbar(preview_window), "record 1 of 2 · 67 B · trimmed in 1 place", "on record 1, title:")

  move_in_the_file("j")

  wait_for_preview_lines(preview_window, { decoder_message(invalid) })
  assert_eq(title_in_winbar(preview_window), "record 2 of 2 · 69 B · not valid JSON", "after the move to record 2, title:")
end)

test("a valid record edited into one that is not valid JSON gets `· not valid JSON` in its title with the decoder's message, and undoing the edit removes it with the formatted lines", function()
  local records = { '{"id":1}', '{"id":2,"name":"second"}' }
  local _, _, preview_window = open_file_with_preview_shown(records, 1)

  edit_in_the_file("$x")

  local edited = vim.api.nvim_get_current_line()
  assert_eq(edited, '{"id":1', "record 1 after the edit:")
  wait_for_preview_lines(preview_window, { decoder_message(edited) })
  assert_eq(title_in_winbar(preview_window), "record 1 of 2 · 7 B · not valid JSON", "after the edit, title:")

  edit_in_the_file("u")

  wait_for_preview_lines(preview_window, formatted_lines(records[1]))
  assert_eq(title_in_winbar(preview_window), "record 1 of 2 · 8 B", "after the undo, title:")
  -- `u` prints its "1 change; before #1" message: only errors are checked.
  assert_eq(vim.v.errmsg, "", "error message:")
end)

test("on a blank record, an empty one ending the file or between two records or one of only spaces and tabs, the title is the record's number, the count and its size, then `· empty line`, opened on it and after a move onto it from a formatted, an invalid and a trimmed record, whose titles have no such ending", function()
  local trimmed = record_trimmed_in_one_place()
  local records = { '{"id":1}', "", '{"a": 1,', " \t \t", trimmed, "" }
  local message = decoder_message(records[3])
  open_jsonl_file(records, 6)
  forget_errors_and_messages()

  local preview_window = open_preview()

  -- A preview that shows no record yet is one empty line too, but has no
  -- winbar: the title tells the two apart.
  wait_for_preview_lines(preview_window, { "" })
  assert_eq(title_in_winbar(preview_window), "record 6 of 6 · 0 B · empty line", "opened on record 6, title:")

  ---@type { keys: string, lines: string[], title: string, moment: string }[]
  local moves = {
    { keys = "gg", lines = formatted_lines(records[1]), title = "record 1 of 6 · 8 B", moment = "after the move to record 1" },
    { keys = "j", lines = { "" }, title = "record 2 of 6 · 0 B · empty line", moment = "after the move from formatted record 1 to empty record 2" },
    { keys = "j", lines = { message }, title = "record 3 of 6 · 8 B · not valid JSON", moment = "after the move from empty record 2 to invalid record 3" },
    { keys = "j", lines = { "" }, title = "record 4 of 6 · 4 B · empty line", moment = "after the move from invalid record 3 to record 4 of spaces and tabs" },
    { keys = "j", lines = formatted_lines(trimmed), title = "record 5 of 6 · 67 B · trimmed in 1 place", moment = "after the move from blank record 4 to trimmed record 5" },
    { keys = "j", lines = { "" }, title = "record 6 of 6 · 0 B · empty line", moment = "after the move from trimmed record 5 to empty record 6" },
  }
  for _, move in ipairs(moves) do
    move_in_the_file(move.keys)

    wait_for_preview_lines(preview_window, move.lines)
    assert_eq(title_in_winbar(preview_window), move.title, move.moment .. ", title:")
  end
  assert_nothing_raised_or_printed()
end)

test("a string much wider than the preview's window wraps in it, at blanks and indented as its line, with nothing off screen to the right, and a window opened later on another buffer has the editor's usual 'wrap', 'linebreak' and 'breakindent'", function()
  -- This config turns the editor's 'wrap' off (lua/andrew/core/options.lua),
  -- and the preview's split takes it from the file's window; with the
  -- editor's default 'wrap' on, a preview that sets nothing would wrap too.
  with_editor_window_options({ wrap = false }, function()
    ---@type string[]
    local words = {}
    for number = 1, 40 do
      words[number] = "word" .. number
    end
    local record = '{"id":1,"message":{"text":"' .. table.concat(words, " ") .. '"}}'
    local file_window, _, preview_window = open_file_with_preview_shown({ record }, 1)
    local lines = formatted_lines(record)

    assert_eq(vim.wo[preview_window].wrap, true, "preview's window, wrap:")
    local window = vim.fn.getwininfo(preview_window)[1]
    local screen_rows = vim.api.nvim_win_text_height(preview_window, {}).all
    _H.assert_true(
      screen_rows > #lines,
      ("the preview's %d lines take more screen rows, they take %d"):format(#lines, screen_rows)
    )
    -- `screenpos()` gives zeros for a character below the window too
    -- (`:help screenpos()`): every row has to be inside it first.
    _H.assert_true(
      screen_rows <= window.height,
      ("the preview's %d screen rows fit its %d rows"):format(screen_rows, window.height)
    )

    --- Where byte `byte` of line `line_number` of the preview is on screen.
    ---@param line_number integer
    ---@param byte integer
    ---@return integer row
    ---@return integer column
    local function screen_position(line_number, byte)
      local position = vim.fn.screenpos(preview_window, line_number, byte)
      return position.row, position.col
    end
    local last_column = window.wincol + window.width - 1
    for line_number, line in ipairs(lines) do
      for byte = 1, #line do
        local row, column = screen_position(line_number, byte)
        _H.assert_true(
          row > 0 and column >= window.wincol and column <= last_column,
          ("byte %d of line %d at row %d, column %d, is inside the window's columns %d to %d"):format(
            byte,
            line_number,
            row,
            column,
            window.wincol,
            last_column
          )
        )
      end
    end

    local long_line_number = 0
    for line_number, line in ipairs(lines) do
      if line:find('"text"', 1, true) then
        long_line_number = line_number
      end
    end
    local long_line = lines[long_line_number]
    local words_checked = 0
    local first_byte, last_byte = long_line:find("word%d+")
    while first_byte and last_byte do
      words_checked = words_checked + 1
      assert_eq(
        (screen_position(long_line_number, last_byte)),
        (screen_position(long_line_number, first_byte)),
        ("screen row of the end of %s, the row of its start:"):format(long_line:sub(first_byte, last_byte))
      )
      first_byte, last_byte = long_line:find("word%d+", last_byte + 1)
    end
    assert_eq(words_checked, #words, "words of the long line checked:")
    ---@type table<integer, integer>
    local first_column_of_row = {}
    local first_row, line_column = screen_position(long_line_number, 1)
    local last_row = first_row
    for byte = 1, #long_line do
      local row, column = screen_position(long_line_number, byte)
      first_column_of_row[row] = math.min(first_column_of_row[row] or column, column)
      last_row = math.max(last_row, row)
    end
    _H.assert_true(last_row > first_row, "the long line continues on more screen rows")
    local indent_column = line_column + #long_line:match("^%s*")
    for row = first_row + 1, last_row do
      assert_eq(
        first_column_of_row[row],
        indent_column,
        ("screen row %d of the long line starts at the line's indent:"):format(row)
      )
    end

    for _, later in ipairs(windows_split_off_onto_another_buffer(preview_window, file_window)) do
      assert_eq(vim.wo[later.window].wrap, false, later.moment .. "wrap:")
      assert_eq(vim.wo[later.window].linebreak, false, later.moment .. "linebreak:")
      assert_eq(vim.wo[later.window].breakindent, false, later.moment .. "breakindent:")
    end
  end)
end)

test("with line numbers, relative line numbers, a sign column and a fold column in the file's window, the preview's window shows none of them and the record's text starts in its first column, while the file's window keeps them, and a window opened later on another buffer has the file's window's values", function()
  -- This config turns 'number', 'relativenumber' and 'signcolumn' on with
  -- `:set`-like writes (lua/andrew/core/options.lua), and a markdown buffer
  -- leaves a 'foldcolumn' in its window the same way (ftplugin/markdown.lua).
  -- Set only in the file's window, as `:setlocal` does, they would never
  -- reach the preview, and the case would pass for the wrong reason.
  with_editor_window_options({ number = true, relativenumber = true, signcolumn = "yes", foldcolumn = "1" }, function()
    local record = '{"id":1,"tags":["a","b"]}'
    local file_window = open_jsonl_file({ record }, 1)
    local file_text_offset = vim.fn.getwininfo(file_window)[1].textoff
    _H.assert_true(
      file_text_offset > 0,
      ("the file's window has columns in front of its text, it has %d"):format(file_text_offset)
    )
    forget_errors_and_messages()

    local preview_window = open_preview()
    wait_for_preview_lines(preview_window, formatted_lines(record))

    assert_eq(vim.wo[preview_window].number, false, "preview's window, number:")
    assert_eq(vim.wo[preview_window].relativenumber, false, "preview's window, relativenumber:")
    assert_eq(vim.wo[preview_window].signcolumn, "no", "preview's window, signcolumn:")
    assert_eq(vim.wo[preview_window].foldcolumn, "0", "preview's window, foldcolumn:")
    local preview = vim.fn.getwininfo(preview_window)[1]
    local first_character = vim.fn.screenpos(preview_window, 1, 1)
    _H.assert_true(first_character.row > 0, "the record's first character is on screen")
    assert_eq(first_character.col, preview.wincol, "screen column of the record's first character, the window's first:")

    assert_eq(vim.wo[file_window].number, true, "file's window, number:")
    assert_eq(vim.wo[file_window].relativenumber, true, "file's window, relativenumber:")
    assert_eq(vim.wo[file_window].signcolumn, "yes", "file's window, signcolumn:")
    assert_eq(vim.wo[file_window].foldcolumn, "1", "file's window, foldcolumn:")
    assert_eq(vim.fn.getwininfo(file_window)[1].textoff, file_text_offset, "columns in front of the file's text:")

    for _, later in ipairs(windows_split_off_onto_another_buffer(preview_window, file_window)) do
      assert_eq(vim.wo[later.window].number, true, later.moment .. "number:")
      assert_eq(vim.wo[later.window].relativenumber, true, later.moment .. "relativenumber:")
      assert_eq(vim.wo[later.window].signcolumn, "yes", later.moment .. "signcolumn:")
      assert_eq(vim.wo[later.window].foldcolumn, "1", later.moment .. "foldcolumn:")
    end
    assert_nothing_raised_or_printed()
  end)
end)

test("while the preview is open its buffer is not in the buffer list and is a scratch buffer: 'buftype' \"nofile\", no swap file, never marked modified, also after another record is written into it, and `:w` in it is refused with E382", function()
  local records = { '{"id":1}', '{"name":"second","tags":["a","b"]}', '{"id":3}' }
  local file_window, file_buffer, preview_window = open_file_with_preview_shown(records, 2)
  local preview_buffer = vim.api.nvim_win_get_buf(preview_window)

  assert_eq(vim.fn.buflisted(preview_buffer), 0, "preview's buffer listed:")
  assert_eq(vim.bo[preview_buffer].buftype, "nofile", "preview's buffer, buftype:")
  -- A "nofile" buffer still gets a swap file once it uses too much memory,
  -- unless 'swapfile' is off (`:help 'buftype'`).
  assert_eq(vim.bo[preview_buffer].swapfile, false, "preview's buffer, swapfile:")
  assert_eq(vim.fn.swapname(preview_buffer), "", "preview's buffer, swap file name:")
  assert_eq(vim.bo[preview_buffer].modified, false, "preview's buffer modified, after the first record:")

  move_in_the_file("j")
  wait_for_preview_lines(preview_window, formatted_lines(records[3]))
  assert_eq(vim.bo[preview_buffer].modified, false, "preview's buffer modified, after another record:")
  assert_eq(vim.fn.buflisted(preview_buffer), 0, "preview's buffer listed, after another record:")

  enter_the_preview(preview_window)
  forget_errors_and_messages()
  type_keys(":w<CR>")
  -- E382 exactly: a buffer that is not a scratch buffer would be written
  -- under its name, or refused with E32 without one.
  _H.assert_match(vim.v.errmsg, "^E382:", "error message after :w:")
  assert_eq(vim.bo[preview_buffer].modified, false, "preview's buffer modified, after :w:")

  type_keys("<C-w>h")
  assert_focus_in_the_file(file_window, file_buffer, { 3, 0 }, "back in the file,")
  forget_errors_and_messages()
end)

test("a change attempted from inside the preview, `x`, `dd` or typed text, is refused with E21 and leaves its lines as they were, while the preview still writes each record's lines into its buffer, which is not modifiable", function()
  local records = { '{"id":1}', '{"name":"second","tags":["a","b"]}', '{"id":3}' }
  local file_window, file_buffer, preview_window = open_file_with_preview_shown(records, 2)
  local preview_buffer = vim.api.nvim_win_get_buf(preview_window)
  assert_eq(vim.bo[preview_buffer].modifiable, false, "preview's buffer modifiable, with the record's lines in it:")

  enter_the_preview(preview_window)
  for _, keys in ipairs({ "x", "dd", "ityped<Esc>" }) do
    forget_errors_and_messages()
    type_keys(keys)
    assert_deep_eq(
      vim.api.nvim_buf_get_lines(preview_buffer, 0, -1, false),
      formatted_lines(records[2]),
      "preview lines after " .. keys .. ":"
    )
    _H.assert_match(vim.v.errmsg, "^E21:", "error message after " .. keys .. ":")
    -- The refused `i` flushes the rest of the typed keys, so Insert mode is
    -- never entered and the text never runs as commands.
    assert_eq(vim.api.nvim_get_mode().mode, "n", "mode after " .. keys .. ":")
  end

  type_keys("<C-w>h")
  assert_focus_in_the_file(file_window, file_buffer, { 2, 0 }, "back in the file,")
  move_in_the_file("j")
  wait_for_preview_lines(preview_window, formatted_lines(records[3]))
  assert_eq(vim.bo[preview_buffer].modifiable, false, "preview's buffer modifiable, after another record:")
  forget_errors_and_messages()
end)

test("after <leader>jr closes the preview its buffer no longer exists, and opening and closing the preview ten times leaves as many buffers, listed or not, as there were before", function()
  local records = { '{"id":1}', '{"id":2}' }
  local file_window = open_jsonl_file(records, 1)
  -- `nvim_list_bufs()` includes unlisted buffers (`:help nvim_list_bufs()`).
  local buffer_count_before = #vim.api.nvim_list_bufs()

  for time = 1, 10 do
    local preview_window = open_preview()
    local preview_buffer = vim.api.nvim_win_get_buf(preview_window)
    -- Closed once the result is in: a result arriving after the close is
    -- another case.
    wait_for_preview_lines(preview_window, formatted_lines(records[1]))

    type_keys("<leader>jr")

    assert_eq(vim.fn.bufexists(preview_buffer), 0, ("preview's buffer exists after close %d:"):format(time))
  end

  assert_eq(#vim.api.nvim_list_bufs(), buffer_count_before, "buffers after ten opens and closes:")
  assert_deep_eq(vim.fn.winlayout(), { "leaf", file_window }, "layout:")
end)

test("the preview of `events.jsonl` has a buffer named `events.jsonl [record]`, the file's own name followed by ` [record]`, which a statusline's `%t` shows; only a label: with another record written into it and `:wall` typed, no file of that name is in the file's directory or in the working directory", function()
  local records = { '{"id":1}', '{"id":2}' }
  local file_directory = _F.make_tmp_dir()
  local working_directory = _F.make_tmp_dir()
  local real_working_directory = vim.fn.getcwd()
  vim.fn.chdir(working_directory)
  -- The working directory is put back also when an assertion fails, so the
  -- later cases run where they always do.
  local ran, error_raised = pcall(function()
    local file_window = open_jsonl_file(records, 1, file_directory .. "/events.jsonl")
    local file_buffer = vim.api.nvim_win_get_buf(file_window)
    forget_errors_and_messages()

    local preview_window = open_preview()
    wait_for_preview_lines(preview_window, formatted_lines(records[1]))

    local preview_name = vim.api.nvim_buf_get_name(vim.api.nvim_win_get_buf(preview_window))
    assert_eq(preview_name, vim.api.nvim_buf_get_name(file_buffer) .. " [record]", "preview's buffer name:")
    -- Whole: `%t` is cut to the window's width otherwise
    -- (`:help nvim_eval_statusline()`).
    assert_eq(
      vim.api.nvim_eval_statusline("%t", { winid = preview_window, maxwidth = 1000 }).str,
      "events.jsonl [record]",
      "`%t` in the preview's window:"
    )

    move_in_the_file("j")
    wait_for_preview_lines(preview_window, formatted_lines(records[2]))
    type_keys(":wall<CR>")

    assert_deep_eq(vim.fn.readdir(file_directory), { "events.jsonl" }, "files in the file's directory:")
    assert_deep_eq(vim.fn.readdir(working_directory), {}, "files in the working directory:")
    assert_preview_beside_the_file(file_window, preview_window, "after :wall,")
    assert_nothing_raised_or_printed()
  end)
  vim.fn.chdir(real_working_directory)
  if not ran then
    error(error_raised, 0)
  end
end)

test("a name another buffer already holds does not stop the preview from opening: it opens beside the file and shows the record under the cursor under its title, and the other buffer keeps its name and lines", function()
  local records = { '{"id":1}', '{"id":2}', '{"id":3}' }
  local file_window, _, first_preview_window = open_file_with_preview_shown(records, 2)
  local preview_name = vim.api.nvim_buf_get_name(vim.api.nvim_win_get_buf(first_preview_window))
  -- Otherwise the case would pass with no name given at all.
  _H.assert_true(preview_name ~= "", "the preview's buffer has a name")
  -- Closing wipes the preview's buffer, which frees its name for another.
  type_keys("<leader>jr")
  local other_buffer = vim.api.nvim_create_buf(false, true)
  vim.api.nvim_buf_set_name(other_buffer, preview_name)
  vim.api.nvim_buf_set_lines(other_buffer, 0, -1, false, { "another buffer" })
  forget_errors_and_messages()

  local preview_window = open_preview()

  assert_preview_beside_the_file(file_window, preview_window, "with the name taken,")
  wait_for_preview_lines(preview_window, formatted_lines(records[2]))
  assert_eq(title_in_winbar(preview_window), "record 2 of 3 · 8 B", "title:")
  assert_eq(vim.api.nvim_buf_get_name(other_buffer), preview_name, "the other buffer's name:")
  assert_deep_eq(
    vim.api.nvim_buf_get_lines(other_buffer, 0, -1, false),
    { "another buffer" },
    "the other buffer's lines:"
  )
  assert_nothing_raised_or_printed()
  vim.api.nvim_buf_delete(other_buffer, { force = true })
end)

test("a JSONL buffer with no file name gets a preview all the same: it opens beside the buffer's window and shows the record under the cursor under its title, with focus left in the buffer", function()
  local records = { '{"id":1}', '{"id":2}', '{"id":3}' }
  local file_window, file_buffer = open_a_buffer_with_no_name(records)
  vim.bo[file_buffer].filetype = "jsonl"
  vim.api.nvim_win_set_cursor(file_window, { 2, 0 })
  assert_eq(vim.api.nvim_buf_get_name(file_buffer), "", "the JSONL buffer's name:")
  forget_errors_and_messages()

  local preview_window = open_preview()

  assert_preview_beside_the_file(file_window, preview_window, "for a buffer with no name,")
  wait_for_preview_lines(preview_window, formatted_lines(records[2]))
  assert_eq(title_in_winbar(preview_window), "record 2 of 3 · 8 B", "title:")
  assert_focus_in_the_file(file_window, file_buffer, { 2, 0 }, "once the record is shown,")
  assert_nothing_raised_or_printed()
end)

test("the preview's buffer has the filetype `jsonl-record`, and the JSONL filetype plugin does not run for it: the entry module attaches to the file's buffer when the file opens and to no buffer when the preview opens", function()
  local records = { '{"id":1}', '{"id":2}' }
  local entry_module = require("andrew.jsonl")
  local real_attach = entry_module.attach
  ---@type integer[]
  local attached_buffers = {}
  ---@param buffer integer
  ---@diagnostic disable-next-line: duplicate-set-field
  entry_module.attach = function(buffer)
    table.insert(attached_buffers, buffer)
    real_attach(buffer)
  end

  local ok, err = pcall(function()
    open_jsonl_file(records, 2)
    local file_buffer = vim.api.nvim_get_current_buf()
    assert_deep_eq(attached_buffers, { file_buffer }, "buffers attached to once the file opens:")
    forget_errors_and_messages()

    local preview_window = open_preview()

    wait_for_preview_lines(preview_window, formatted_lines(records[2]))
    local preview_buffer = vim.api.nvim_win_get_buf(preview_window)
    assert_eq(vim.bo[preview_buffer].filetype, "jsonl-record", "the preview's filetype:")
    assert_deep_eq(attached_buffers, { file_buffer }, "buffers attached to once the preview shows the record:")
    assert_nothing_raised_or_printed()
  end)
  entry_module.attach = real_attach
  if not ok then
    error(err, 0)
  end
end)

--- The public half of `vim.lsp.rpc.Client`, which a stand-in server is.
---@class JsonlStandInLanguageServer
---@field request fun(method: vim.lsp.protocol.Method.ClientToServer.Request, params: table?, callback: fun(err?: lsp.ResponseError, result: any, request_id: integer), notify_reply_callback?: fun(message_id: integer)): boolean, integer?
---@field notify fun(method: vim.lsp.protocol.Method.ClientToServer.Notification, params: any): boolean
---@field is_closing fun(): boolean
---@field terminate fun()

--- A language server answered in the editor itself: it answers
--- `initialize` with no capabilities and every other request with nothing,
--- and exits when terminated (`:help vim.lsp.ClientConfig`, `cmd`).
---@param dispatchers vim.lsp.rpc.Dispatchers
---@return vim.lsp.rpc.Client
local function stand_in_server(dispatchers)
  local is_closing, request_count = false, 0
  ---@type JsonlStandInLanguageServer
  local server = {
    ---@param method vim.lsp.protocol.Method.ClientToServer.Request
    ---@param _ table?
    ---@param callback fun(err?: lsp.ResponseError, result: any, request_id: integer)
    ---@return boolean
    ---@return integer?
    request = function(method, _, callback)
      request_count = request_count + 1
      local request_id = request_count
      vim.schedule(function()
        callback(nil, method == "initialize" and { capabilities = {} } or nil, request_id)
      end)
      return true, request_id
    end,
    ---@return boolean
    notify = function()
      return true
    end,
    ---@return boolean
    is_closing = function()
      return is_closing
    end,
    terminate = function()
      if not is_closing then
        is_closing = true
        dispatchers.on_exit(0, 0)
      end
    end,
  }
  return server --[[@as vim.lsp.rpc.Client]]
end

--- The names of the clients attached to `buffer`, sorted.
---@param buffer integer
---@return string[]
local function client_names(buffer)
  ---@type string[]
  local names = {}
  for _, client in ipairs(vim.lsp.get_clients({ bufnr = buffer })) do
    table.insert(names, client.name)
  end
  table.sort(names)
  return names
end

--- Runs `action` with two language servers standing in, one started on the
--- filetype event of `json`, `jsonc` and `jsonl` and one enabled for every
--- file, then takes them away, also when `action` raises, and asserts that
--- no client is left running.
---@param action fun(server_names: string[]) given the two servers' names, sorted as `client_names` gives them
local function with_language_servers_standing_in(action)
  local started_on_json_filetypes = "record_preview_spec_json_filetypes"
  local enabled_for_every_file = "record_preview_spec_every_file"
  local augroup = vim.api.nvim_create_augroup("record_preview_spec_language_servers", { clear = true })
  vim.api.nvim_create_autocmd("FileType", {
    group = augroup,
    pattern = { "json", "jsonc", "jsonl" },
    ---@param event vim.api.keyset.create_autocmd.callback_args
    callback = function(event)
      vim.lsp.start({ name = started_on_json_filetypes, cmd = stand_in_server }, { bufnr = event.buf })
    end,
  })
  vim.lsp.config(enabled_for_every_file, { cmd = stand_in_server })
  vim.lsp.enable(enabled_for_every_file)

  local ok, err = pcall(action, { enabled_for_every_file, started_on_json_filetypes })
  vim.api.nvim_del_augroup_by_id(augroup)
  vim.lsp.enable(enabled_for_every_file, false)
  for _, client in ipairs(vim.lsp.get_clients()) do
    client:stop(true)
  end
  vim.wait(_J.RESULT_LIMIT_MS, function()
    return #vim.lsp.get_clients() == 0
  end)
  if not ok then
    error(err, 0)
  end
  assert_eq(#vim.lsp.get_clients(), 0, "clients left running:")
end

--- Waits for the clients of `server_names` to attach to `buffer` and asserts
--- that they have.
---@param buffer integer
---@param server_names string[] sorted as `client_names` gives them
---@param what string the buffer, for the failure message
local function assert_clients_attached(buffer, server_names, what)
  vim.wait(_J.RESULT_LIMIT_MS, function()
    return _H.deep_equal(client_names(buffer), server_names)
  end)
  assert_deep_eq(client_names(buffer), server_names, ("clients attached to %s:"):format(what))
end

test("no language server client attaches to the preview's buffer, neither one started on the filetype event of `json`, `jsonc` and `jsonl` nor one enabled for every file, while both attach to the file's buffer", function()
  local records = { '{"id":1}', '{"id":2}' }
  ---@param server_names string[]
  with_language_servers_standing_in(function(server_names)
    open_jsonl_file(records, 2)
    local file_buffer = vim.api.nvim_get_current_buf()
    assert_clients_attached(file_buffer, server_names, "the file's buffer")
    forget_errors_and_messages()

    local preview_window = open_preview()

    wait_for_preview_lines(preview_window, formatted_lines(records[2]))
    local preview_buffer = vim.api.nvim_win_get_buf(preview_window)
    assert_deep_eq(client_names(preview_buffer), {}, "clients attached to the preview's buffer:")
    assert_nothing_raised_or_printed()
  end)
end)

--- Runs `action` with the JSON filetypes given a parser and a treesitter
--- highlighter started on the filetype event of every filetype that has
--- one, then takes both away, also when `action` raises. Neovim's own Lua
--- parser stands in for a JSON one, which `-u NONE` lacks (`:help
--- vim.treesitter.language.register()`).
---@param action fun()
local function with_a_treesitter_highlighter_on_every_filetype_with_a_parser(action)
  vim.treesitter.language.register("lua", { "json", "jsonl" })
  local augroup = vim.api.nvim_create_augroup("record_preview_spec_treesitter", { clear = true })
  vim.api.nvim_create_autocmd("FileType", {
    group = augroup,
    ---@param event vim.api.keyset.create_autocmd.callback_args
    callback = function(event)
      pcall(vim.treesitter.start, event.buf)
    end,
  })

  local ok, err = pcall(action)
  vim.api.nvim_del_augroup_by_id(augroup)
  -- `register()` can only be overridden (`:help vim.treesitter.language.register()`).
  vim.treesitter.language.register("json", "json")
  vim.treesitter.language.register("jsonl", "jsonl")
  if not ok then
    error(err, 0)
  end
end

test("no treesitter highlighter is active on the preview's buffer and no parser can be made for it, while the file's buffer, its filetype given a parser, is highlighted", function()
  local records = { '{"id":1}', '{"id":2}' }
  with_a_treesitter_highlighter_on_every_filetype_with_a_parser(function()
    open_jsonl_file(records, 2)
    local file_buffer = vim.api.nvim_get_current_buf()
    _H.assert_true(vim.treesitter.highlighter.active[file_buffer] ~= nil, "a highlighter is active on the file's buffer")
    forget_errors_and_messages()

    local preview_window = open_preview()

    wait_for_preview_lines(preview_window, formatted_lines(records[2]))
    local preview_buffer = vim.api.nvim_win_get_buf(preview_window)
    _H.assert_true(
      vim.treesitter.highlighter.active[preview_buffer] == nil,
      "no highlighter is active on the preview's buffer"
    )
    _H.assert_true(
      vim.treesitter.get_parser(preview_buffer, nil, { error = false }) == nil,
      "no parser can be made for the preview's buffer"
    )
    assert_nothing_raised_or_printed()
  end)
end)

test("with focus moved into the preview's window, q closes the preview and focus is in the file's window, on the same record and column, in Normal mode, also with another window below the preview, entered from the file's window or from that window, and nothing is raised or printed", function()
  for _, route in ipairs({ "from the file's window", "from the window below the preview" }) do
    local records = { '{"id":1}', '{"name":"second","tags":["a","b"]}', '{"id":3}' }
    local file_window, file_buffer, preview_window = open_file_with_preview_shown(records, 2)
    put_the_cursor_in_column_5_of_record_2(file_window)
    local window_below = open_a_window_below_the_preview(preview_window)
    if route == "from the file's window" then
      enter_the_preview(preview_window)
    else
      type_keys("<C-w>l<C-w>j<C-w>k")
      assert_eq(vim.api.nvim_get_current_win(), preview_window, route .. ", current window before q:")
    end
    forget_errors_and_messages()

    type_keys("q")

    assert_windows_side_by_side({ file_window, window_below }, route .. ", after q,")
    assert_focus_in_the_file(file_window, file_buffer, { 2, 5 }, route .. ", after q,")
    assert_nothing_raised_or_printed()
  end
end)

test("q is mapped in the preview's buffer only, with a description saying it closes the record preview; in the JSONL buffer it is not mapped and starts recording a macro", function()
  local file_window, file_buffer, preview_window = open_file_with_preview_shown({ '{"id":1}', '{"id":2}' }, 1)
  enter_the_preview(preview_window)
  local mapping_in_the_preview = vim.fn.maparg("q", "n", false, true)
  type_keys("<C-w>h")
  assert_focus_in_the_file(file_window, file_buffer, { 1, 0 }, "after <C-w>h,")

  -- `buffer` is 1 for a mapping local to the buffer (`:help maparg()`).
  assert_eq(mapping_in_the_preview.buffer, 1, "q in the preview is local to its buffer:")
  assert_eq(mapping_in_the_preview.desc, "JSONL: close the record preview", "description of q in the preview:")
  _H.assert_true(next(vim.fn.maparg("q", "n", false, true)) == nil, "q is not mapped in the JSONL buffer")
  type_keys("qa")
  local register_recorded_into = vim.fn.reg_recording()
  -- Stopped before the assertions, so that a failure leaves no recording
  -- running.
  type_keys("q")
  assert_eq(register_recorded_into, "a", "register recorded into after qa in the file:")
  assert_eq(vim.fn.reg_recording(), "", "register recorded into after q in the file:")
  assert_preview_beside_the_file(file_window, preview_window, "after qa and q in the file,")
end)

test("after q closed the preview, <leader>jr in the file opens a preview again, beside the file, showing the record the cursor is on then, and nothing is raised or printed", function()
  local records = { '{"id":1}', '{"name":"second"}', '{"id":3}' }
  local file_window, _, preview_window = open_file_with_preview_shown(records, 2)
  close_the_preview(preview_window, "q in the preview", "after q in the preview,")
  vim.api.nvim_win_set_cursor(file_window, { 3, 0 })
  forget_errors_and_messages()

  local reopened_preview_window = open_preview()

  assert_preview_beside_the_file(file_window, reopened_preview_window, "after <leader>jr,")
  wait_for_preview_lines(reopened_preview_window, formatted_lines(records[3]))
  assert_nothing_raised_or_printed()
end)

test("another file opened in the JSONL file's window closes the preview, leaving that window alone, and nothing is raised or printed", function()
  local file_window, _, preview_window = open_file_with_preview_shown({ '{"id":1}', '{"id":2}' }, 2)
  forget_errors_and_messages()

  edit_another_file()

  wait_for_the_preview_to_close(preview_window, "after another file was opened in the file's window,")
  assert_deep_eq(vim.fn.winlayout(), { "leaf", file_window }, "layout after the preview closed:")
  assert_nothing_raised_or_printed()
end)

test("closing the JSONL file's window with another ordinary window open closes the preview, leaving that other window, and nothing is raised or printed", function()
  local file_window, _, preview_window = open_file_with_preview_shown({ '{"id":1}', '{"id":2}' }, 2)
  forget_errors_and_messages()

  local other_window = close_the_files_window(file_window)

  wait_for_the_preview_to_close(preview_window, "after <C-w>c in the file's window,")
  assert_deep_eq(vim.fn.winlayout(), { "leaf", other_window }, "layout after the preview closed:")
  assert_nothing_raised_or_printed()
end)

test("with the JSONL file in two windows, closing or replacing one of them keeps the preview, and once the second goes, closed or replaced, the preview closes, and nothing is raised or printed", function()
  ---@type { first: JsonlWindowLeaving, second: JsonlWindowLeaving }[]
  local routes = { { first = "closed", second = "replaced" }, { first = "replaced", second = "closed" } }
  for _, route in ipairs(routes) do
    ---@type string
    local moment = "the first window " .. route.first .. ", the second " .. route.second .. ","
    local file_window, file_buffer, preview_window = open_file_with_preview_shown({ '{"id":1}', '{"id":2}' }, 2)
    local second_file_window = vim.api.nvim_open_win(file_buffer, false, { split = "below", win = file_window })
    forget_errors_and_messages()
    --- Gives focus to `window`, then closes it with <C-w>c or opens another
    --- file in it.
    ---@param window integer
    ---@param how JsonlWindowLeaving
    local function let_go(window, how)
      vim.api.nvim_set_current_win(window)
      if how == "closed" then
        type_keys("<C-w>c")
      else
        edit_another_file()
      end
    end

    let_go(file_window, route.first)
    -- What the window's going deferred has run, so a preview that was
    -- closing would be closed by now.
    _J.run_scheduled_callbacks()

    _H.assert_true(vim.api.nvim_win_is_valid(preview_window), moment .. " after the first, the preview's window is open")

    let_go(second_file_window, route.second)

    wait_for_the_preview_to_close(preview_window, moment .. " after the second,")
    assert_nothing_raised_or_printed()
  end
end)

test("after the JSONL file left its last window, replaced or closed, showing the file again and pressing <leader>jr opens a preview as on a fresh file: beside it, on the record under the cursor, under its title, its buffer named after the file, with focus left in the file, and nothing is raised or printed", function()
  ---@type JsonlWindowLeaving[]
  local routes = { "replaced", "closed" }
  for _, route in ipairs(routes) do
    ---@type string
    local moment = "the file's window " .. route .. ","
    local records = { '{"id":1}', '{"name":"second"}', '{"id":3}' }
    local file_window, file_buffer, preview_window = open_file_with_preview_shown(records, 2)
    if route == "replaced" then
      edit_another_file()
    else
      close_the_files_window(file_window)
    end
    wait_for_the_preview_to_close(preview_window, moment)
    local window = vim.api.nvim_get_current_win()
    vim.cmd.buffer(file_buffer)
    assert_preview_opens_as_on_a_fresh_file(window, file_buffer, records, "record 3 of 3 · 8 B", moment)
  end
end)

test("wiping the JSONL file's buffer out while it is in a window closes the preview's window and wipes its buffer, with only the file and the preview open or with another ordinary window open, and nothing is raised or printed", function()
  ---@type string[]
  local routes = { "only the file and the preview open", "another ordinary window open" }
  for _, route in ipairs(routes) do
    ---@type string
    local moment = route .. ","
    local file_window, file_buffer, preview_window = open_file_with_preview_shown({ '{"id":1}', '{"id":2}' }, 2)
    local preview_buffer = vim.api.nvim_win_get_buf(preview_window)
    -- With nothing else listed, Neovim empties the file's window rather than
    -- closing it (`:help :bdelete`); with another window open, it closes it.
    local remaining_window = file_window
    if route == "another ordinary window open" then
      remaining_window = open_another_window_below(file_window)
    end
    forget_errors_and_messages()

    vim.cmd.bwipeout()

    _H.assert_false(vim.api.nvim_buf_is_valid(file_buffer), moment .. " the file's buffer exists:")
    wait_for_the_preview_to_close(preview_window, moment .. " after :bwipeout in the file's window,")
    _H.assert_false(vim.api.nvim_buf_is_valid(preview_buffer), moment .. " the preview's buffer exists:")
    assert_deep_eq(vim.fn.winlayout(), { "leaf", remaining_window }, moment .. " layout after the preview closed:")
    assert_nothing_raised_or_printed()
  end
end)

test("a JSONL buffer with no name and no text, which Neovim reuses for another file opened in its window, closes its preview, leaving that window alone, and nothing is raised or printed", function()
  local file_window, file_buffer = open_a_buffer_with_no_name()
  vim.bo[file_buffer].filetype = "jsonl"
  local preview_window = open_preview()
  vim.wait(_J.RESULT_LIMIT_MS, function()
    return has_winbar(preview_window)
  end, 10)
  assert_eq(title_in_winbar(preview_window), "record 1 of 1 · 0 B · empty line", "title before another file was opened:")
  forget_errors_and_messages()

  edit_another_file()

  -- Reused, not replaced: the same buffer number holds the other file
  -- (`:help buffer-reuse`), and its window never let go of it.
  assert_eq(vim.api.nvim_get_current_buf(), file_buffer, "buffer of the file's window after another file was opened:")
  wait_for_the_preview_to_close(preview_window, "after another file was opened in the reused buffer,")
  assert_deep_eq(vim.fn.winlayout(), { "leaf", file_window }, "layout after the preview closed:")
  assert_nothing_raised_or_printed()
end)

test("wiping the JSONL file's buffer out when that leaves the preview's window the last one, from the file's window with another buffer listed or from the preview's window, wipes the preview's buffer, and that window shows another buffer with no title; nothing is raised or printed", function()
  ---@type string[]
  local routes = { "from the file's window, another buffer listed", "from the preview's window" }
  for _, route in ipairs(routes) do
    ---@type string
    local moment = route .. ","
    local _, file_buffer, preview_window = open_file_with_preview_shown({ '{"id":1}', '{"id":2}' }, 2)
    local preview_buffer = vim.api.nvim_win_get_buf(preview_window)
    ---@type integer?
    local other_buffer = nil
    if route == "from the preview's window" then
      enter_the_preview(preview_window)
    else
      other_buffer = vim.api.nvim_create_buf(true, false)
    end
    forget_errors_and_messages()

    vim.cmd.bwipeout(tostring(file_buffer))

    -- The last window cannot be closed (`:help E444`): what goes is the
    -- preview's buffer, wiped in a deferred callback.
    vim.wait(_J.RESULT_LIMIT_MS, function()
      return not vim.api.nvim_buf_is_valid(preview_buffer)
    end, 10)
    _H.assert_false(vim.api.nvim_buf_is_valid(preview_buffer), moment .. " the preview's buffer exists:")
    _H.assert_false(vim.api.nvim_buf_is_valid(file_buffer), moment .. " the file's buffer exists:")
    assert_deep_eq(vim.fn.winlayout(), { "leaf", preview_window }, moment .. " layout:")
    _H.assert_false(has_winbar(preview_window), moment .. " the window left has a winbar:")
    if other_buffer then
      assert_eq(vim.api.nvim_win_get_buf(preview_window), other_buffer, moment .. " buffer of the window left:")
    end
    assert_nothing_raised_or_printed()
  end
end)

test("after the JSONL file's buffer was wiped out, <leader>jr opens a preview as on a fresh file, on another JSONL file and on the same file opened again: beside it, on the record under the cursor, under its title, its buffer named after the file, with focus left in the file, and nothing is raised or printed", function()
  ---@type string[]
  local routes = { "another JSONL file", "the same file opened again" }
  for _, route in ipairs(routes) do
    ---@type string
    local moment = route .. ","
    local records = { '{"id":1}', '{"name":"second"}', '{"id":3}' }
    local file_window, file_buffer, preview_window = open_file_with_preview_shown(records, 2)
    local path = vim.api.nvim_buf_get_name(file_buffer)
    vim.cmd.bwipeout()
    wait_for_the_preview_to_close(preview_window, moment .. " after :bwipeout,")
    if route == "another JSONL file" then
      path = vim.fn.tempname() .. ".jsonl"
      vim.fn.writefile(records, path)
    end
    -- Not `open_jsonl_file`, whose `:only` and `:%bwipeout!` would tidy away
    -- whatever the wipe left behind.
    vim.cmd.edit(vim.fn.fnameescape(path))
    local reopened_file_buffer = vim.api.nvim_get_current_buf()
    assert_preview_opens_as_on_a_fresh_file(file_window, reopened_file_buffer, records, "record 3 of 3 · 8 B", moment)
  end
end)

test("in a child Neovim, :q in one of two windows on the JSONL file closes that window only and the preview stays, and :q in the file's window with another ordinary window open closes that window; Neovim stays open both times and nothing is raised", function()
  ---@type { moment: string, setup: string, layout: table }[]
  local routes = {
    {
      moment = "the file in two windows,",
      setup = "local file_window, file_buffer = ...\n"
        .. "vim.api.nvim_open_win(file_buffer, false, { split = 'below', win = file_window })",
      layout = { "row", { { "leaf", "file" }, { "leaf", "preview" } } },
    },
    {
      moment = "another ordinary window open,",
      setup = "local file_window, _, _J = ...\n_J.open_another_window_below(file_window)",
      layout = { "leaf", "other" },
    },
  }
  for _, route in ipairs(routes) do
    local run = run_in_a_child_neovim({ setup = route.setup, keys = ":q<CR>" })

    assert_eq(run.code, 3, route.moment .. " exit code " .. run.details .. ":")
    local report = run.after_the_keys
    assert_deep_eq(report and report.layout, route.layout, route.moment .. " windows after :q:")
    assert_eq(report and report.errmsg, "", route.moment .. " last error message:")
  end
end)

test("in a child Neovim holding only the JSONL file and its preview, :q or :qa typed while a record of several megabytes is being formatted ends Neovim with exit code 0 within the time a case allows one result to arrive, and typed with no request running ends it at once; nothing but the command typed is on its error output", function()
  assert_quit_ends_neovim_cleanly({
    {
      moment = "while the record is being formatted,",
      records = { record_of_several_megabytes(), '{"id":2}' },
      cursor_record = 1,
      typed_while_formatting = true,
      exit_limit_ms = _J.RESULT_LIMIT_MS,
      requests_returned = 0,
    },
    {
      moment = "with the record shown and no request running,",
      records = { '{"id":1}', '{"id":2}' },
      cursor_record = 2,
      typed_while_formatting = false,
      -- At once: a hundred times the few milliseconds such a quit takes, and
      -- less than the record of several megabytes keeps a worker thread busy.
      exit_limit_ms = 500,
      requests_returned = 1,
    },
  })
end)

test("after the preview is closed by hand, with :close or <C-w>c in its window, :only in the file's window or its buffer wiped out, the first <leader>jr in the file opens a preview as on a fresh file, also when typed before the close's teardown has finished, and that preview follows the cursor", function()
  for _, route in ipairs(ways_to_close_by_hand) do
    for _, typed_ahead in ipairs({ true, false }) do
      ---@type string
      local moment = ("after %s, <leader>jr %s,"):format(
        route,
        typed_ahead and "typed ahead" or "once the close's teardown has finished"
      )
      local records = { '{"id":1}', '{"name":"second"}', '{"id":3}' }
      local file_window, file_buffer, preview_window = open_file_with_preview_shown(records, 2)
      close_the_preview_before_the_next_key(preview_window, route, typed_ahead, moment)

      local reopened_preview_window =
        assert_preview_opens_as_on_a_fresh_file(file_window, file_buffer, records, "record 3 of 3 · 8 B", moment)

      move_in_the_file("gg")
      wait_for_preview_lines(reopened_preview_window, formatted_lines(records[1]))
      assert_preview_beside_the_file(file_window, reopened_preview_window, moment .. " after gg,")
      assert_nothing_raised_or_printed()
    end
  end
end)

test("a preview closed by hand, with :close or <C-w>c in its window, :only in the file's window or its buffer wiped out, prints no error, and moving to another record in the file afterwards opens no window, starts no worker request, leaves the file's lines and the buffers as they were, and raises or prints nothing", function()
  for _, route in ipairs(ways_to_close_by_hand) do
    ---@type string
    local moment = "after " .. route .. ","
    local records = { '{"id":1}', '{"id":2}', '{"id":3}' }
    local file_window, file_buffer, preview_window = open_file_with_preview_shown(records, 1)
    forget_errors_and_messages()
    close_the_preview(preview_window, route, moment)
    -- The close's teardown, and what it deferred, have finished.
    _J.run_scheduled_callbacks()
    assert_nothing_raised_or_printed()
    local buffers = vim.api.nvim_list_bufs()

    local requests = _J.count_worker_requests_during(function()
      move_in_the_file("j")
    end)
    _J.run_scheduled_callbacks()

    assert_deep_eq(vim.fn.winlayout(), { "leaf", file_window }, moment .. " layout after the move:")
    assert_focus_in_the_file(file_window, file_buffer, { 2, 0 }, moment .. " after the move,")
    assert_eq(requests.started, 0, moment .. " worker requests started by the move:")
    assert_deep_eq(vim.api.nvim_list_bufs(), buffers, moment .. " buffers after the move:")
    assert_deep_eq(vim.api.nvim_buf_get_lines(file_buffer, 0, -1, true), records, moment .. " the file's lines:")
    _H.assert_false(vim.bo[file_buffer].modified, moment .. " the file's buffer is modified:")
    assert_nothing_raised_or_printed()
  end
end)

--- Every way the late-result cases close the preview while a record is
--- being formatted, in the order they try them.
---@type JsonlClosing[]
local ways_to_close_while_formatting = { "<leader>jr in the file", "the preview's buffer wiped out" }

--- Of the one formatting request counted in `requests`, started before the
--- preview closed, asserts that it had not returned when the preview closed,
--- waits until it has, and asserts that its result changed nothing: the
--- file's window is the only one, the buffers are `buffers`, focus is in the
--- file's window with its cursor at `cursor`, and nothing is raised or
--- printed. Call it right after the close, with nothing that runs events in
--- between.
---@param requests JsonlWorkerRequests
---@param file_window integer
---@param file_buffer integer
---@param buffers integer[] the buffers before the preview opened
---@param cursor integer[] the file's cursor, as `nvim_win_get_cursor()` gives it
---@param moment string when, for the failure message
local function assert_the_preview_stays_closed_once_the_request_returned(
  requests,
  file_window,
  file_buffer,
  buffers,
  cursor,
  moment
)
  -- Otherwise the case could pass merely because the result arrived before
  -- the close.
  assert_eq(requests.returned, 0, moment .. " requests returned when the preview closed:")
  _J.wait_for_every_request_to_return(requests)

  assert_eq(requests.started, 1, moment .. " requests started:")
  assert_deep_eq(vim.fn.winlayout(), { "leaf", file_window }, moment .. " layout once the request returned:")
  assert_deep_eq(vim.api.nvim_list_bufs(), buffers, moment .. " buffers once the request returned:")
  assert_focus_in_the_file(file_window, file_buffer, cursor, moment .. " once the request returned,")
  assert_nothing_raised_or_printed()
end

test("closed with <leader>jr in the file or by wiping its buffer out while a record of several megabytes is being formatted, the preview stays closed once that request has returned: no window appears, no buffer is created, focus stays in the file, and nothing is raised or printed", function()
  local records = { record_of_several_megabytes(), '{"id":2}' }
  for _, how in ipairs(ways_to_close_while_formatting) do
    ---@type string
    local moment = "closed with " .. how .. ","
    local file_window = open_jsonl_file(records, 1)
    local file_buffer = vim.api.nvim_win_get_buf(file_window)
    local buffers = vim.api.nvim_list_bufs()
    forget_errors_and_messages()

    local requests = _J.count_worker_requests_during(function()
      close_the_preview(open_preview(), how, moment)
    end)
    assert_the_preview_stays_closed_once_the_request_returned(requests, file_window, file_buffer, buffers, { 1, 0 }, moment)
  end
end)

test("closed with <leader>jr in the file or by wiping its buffer out while a record of several megabytes is being formatted, then opened again on another record before that request returns, the preview shows that record, and still does, lines, change count and title, once the old request has returned", function()
  local records = { record_of_several_megabytes(), '{"id":2,"name":"second"}', '{"id":3}' }
  local expected = formatted_lines(records[2])
  for _, how in ipairs(ways_to_close_while_formatting) do
    ---@type string
    local moment = "closed with " .. how .. ","
    local file_window = open_jsonl_file(records, 1)
    local file_buffer = vim.api.nvim_win_get_buf(file_window)
    forget_errors_and_messages()

    ---@type integer
    local preview_window
    local requests = _J.count_worker_requests_during(function()
      close_the_preview_before_the_next_key(open_preview(), how, false, moment)
      move_in_the_file("j")
      preview_window = open_preview()
    end)
    -- Otherwise the case could pass merely because the old result arrived
    -- before the preview opened again.
    assert_eq(requests.returned, 0, moment .. " requests returned when the preview opened again:")
    wait_for_preview_lines(preview_window, expected)
    assert_the_late_result_writes_nothing(preview_window, requests, moment)
    assert_eq(title_in_winbar(preview_window), "record 2 of 3 · 24 B", moment .. " title once the old request returned:")
    assert_preview_beside_the_file(file_window, preview_window, moment .. " once the old request returned,")
    assert_focus_in_the_file(file_window, file_buffer, { 2, 0 }, moment .. " once the old request returned,")
    assert_nothing_raised_or_printed()
  end
end)

--- A mapping as `maplist()` gives it, the fields the cases read (`:help
--- mapping-dict`).
---@class JsonlMapping
---@field mode string the modes it is defined for, `n` for Normal mode
---@field lhsraw string its {lhs} as raw bytes, `<Leader>` replaced
---@field buffer integer 1 for a mapping local to the buffer
---@field desc? string

--- The mappings beginning with `<leader>j`, global or local to the current
--- buffer, in every mode (`:help maplist()`), each as
--- `<mode> <leader>…, global|local to the buffer: <description>`, sorted.
---@return string[]
local function mappings_beginning_with_leader_j()
  -- `:help mapleader`: unset or empty, `<Leader>` is a backslash.
  ---@type string
  local leader = (vim.g.mapleader == nil or vim.g.mapleader == "") and "\\" or vim.g.mapleader
  ---@type string[]
  local mappings = {}
  for _, mapping in ipairs(vim.fn.maplist() --[[@as JsonlMapping[] ]]) do
    if vim.startswith(mapping.lhsraw, leader .. "j") then
      table.insert(
        mappings,
        ("%s <leader>%s, %s: %s"):format(
          mapping.mode,
          mapping.lhsraw:sub(#leader + 1),
          mapping.buffer == 1 and "local to the buffer" or "global",
          mapping.desc or "no description"
        )
      )
    end
  end
  table.sort(mappings)
  return mappings
end

--- What `mappings_beginning_with_leader_j()` gives in a JSONL buffer, sorted:
--- `<leader>jR` before `<leader>jr`.
---@type string[]
local leader_j_mappings_of_a_jsonl_buffer = {
  "n <leader>jR, local to the buffer: JSONL: toggle showing the record under the cursor in full in the record preview",
  "n <leader>jr, local to the buffer: JSONL: toggle the record preview of the record under the cursor",
}

--- Edits a new temporary file ending in `extension`, holding `lines`, in the
--- current window, and asserts that its filetype is detected as `filetype`:
--- a filetype left undetected would let a case pass for the wrong reason.
---@param extension string
---@param lines string[]
---@param filetype string
---@param moment string where, for the failure message
local function edit_a_new_file(extension, lines, filetype, moment)
  local path = vim.fn.tempname() .. extension
  vim.fn.writefile(lines, path)
  vim.cmd.edit(vim.fn.fnameescape(path))
  assert_eq(vim.bo.filetype, filetype, moment .. " filetype:")
end

test("in a JSONL buffer <leader>jr is mapped in Normal mode, local to the buffer, with its description, and no mapping beginning with <leader>j is global, also once the preview was opened and closed; in a text file and a JSON file opened afterwards, and in the JSONL buffer once its filetype is changed, <leader>jr is not mapped", function()
  local file_window = open_jsonl_file({ '{"id":1}', '{"id":2}' }, 1)
  local file_buffer = vim.api.nvim_win_get_buf(file_window)
  forget_errors_and_messages()

  assert_deep_eq(mappings_beginning_with_leader_j(), leader_j_mappings_of_a_jsonl_buffer, "in the JSONL buffer:")

  -- Whatever loading the record preview maps is in the session from here on.
  local preview_window = open_preview()
  wait_for_preview_lines(preview_window, formatted_lines('{"id":1}'))
  close_the_preview(preview_window, "<leader>jr in the file", "closed with <leader>jr in the file,")
  _J.run_scheduled_callbacks()
  assert_deep_eq(
    mappings_beginning_with_leader_j(),
    leader_j_mappings_of_a_jsonl_buffer,
    "in the JSONL buffer after its preview was opened and closed:"
  )

  for _, other in ipairs({ { extension = ".txt", filetype = "text" }, { extension = ".json", filetype = "json" } }) do
    ---@type string
    local moment = "in a " .. other.filetype .. " file opened after the JSONL file,"
    edit_a_new_file(other.extension, { '{"id":3}' }, other.filetype, moment)
    assert_deep_eq(mappings_beginning_with_leader_j(), {}, moment)
  end

  vim.cmd.buffer(file_buffer)
  assert_deep_eq(mappings_beginning_with_leader_j(), leader_j_mappings_of_a_jsonl_buffer, "back in the JSONL buffer:")
  vim.cmd("setlocal filetype=text")
  assert_deep_eq(mappings_beginning_with_leader_j(), {}, "in the JSONL buffer with its filetype changed to text:")
  assert_nothing_raised_or_printed()
end)

test("every JSONL buffer gets <leader>jr: a second JSONL file, while the first keeps it, and a buffer whose filetype is set to `jsonl` by hand; setting a JSONL buffer's filetype again leaves one mapping, which still opens and closes the preview, and nothing is raised or printed", function()
  local first_window = open_jsonl_file({ '{"id":1}' }, 1)
  local first_buffer = vim.api.nvim_win_get_buf(first_window)
  forget_errors_and_messages()

  edit_a_new_file(".jsonl", { '{"id":2}' }, "jsonl", "in the second JSONL file,")
  assert_deep_eq(mappings_beginning_with_leader_j(), leader_j_mappings_of_a_jsonl_buffer, "in the second JSONL file:")
  vim.cmd.buffer(first_buffer)
  assert_deep_eq(mappings_beginning_with_leader_j(), leader_j_mappings_of_a_jsonl_buffer, "back in the first JSONL file:")

  edit_a_new_file(".txt", { '{"id":3}' }, "text", "in a text file,")
  assert_deep_eq(mappings_beginning_with_leader_j(), {}, "in a text file:")
  vim.cmd("setlocal filetype=jsonl")
  assert_deep_eq(
    mappings_beginning_with_leader_j(),
    leader_j_mappings_of_a_jsonl_buffer,
    "in the text file with its filetype set to jsonl by hand:"
  )
  vim.cmd("setlocal filetype=jsonl")
  assert_deep_eq(
    mappings_beginning_with_leader_j(),
    leader_j_mappings_of_a_jsonl_buffer,
    "in that buffer with its filetype set to jsonl again:"
  )

  local preview_window = open_preview()
  wait_for_preview_lines(preview_window, formatted_lines('{"id":3}'))
  close_the_preview(preview_window, "<leader>jr in the file", "in that buffer, closed with <leader>jr,")
  _J.run_scheduled_callbacks()
  assert_nothing_raised_or_printed()
end)

test("a window showing a JSONL file does not wrap, with the editor's 'wrap' on or off: each record takes one screen row, also one wider than the window, which zl scrolls sideways, and also with the preview open; a text file opened in the file's window or in a window split off it wraps as the editor's 'wrap' says", function()
  -- With the editor's 'wrap' off, as this config sets it, a JSONL window
  -- that sets nothing would not wrap either: only the run with it on shows
  -- the file's window's own value.
  for _, editor_wrap in ipairs({ true, false }) do
    with_editor_window_options({ wrap = editor_wrap }, function()
      local moment = ("with the editor's 'wrap' %s,"):format(editor_wrap and "on" or "off")
      local wide_text = ("abcdefghij "):rep(30)
      local wide_record = '{"id":2,"text":"' .. wide_text .. '"}'
      local records = { '{"id":1}', wide_record, '{"id":3}' }
      local file_window = open_jsonl_file(records, 2)
      local file_buffer = vim.api.nvim_win_get_buf(file_window)
      local window = vim.fn.getwininfo(file_window)[1]
      _H.assert_true(
        #wide_record > window.width,
        ("record 2, of %d bytes, is wider than the file's window of %d columns"):format(#wide_record, window.width)
      )
      forget_errors_and_messages()

      assert_eq(vim.wo[file_window].wrap, false, moment .. " the file's window, wrap:")
      assert_eq(
        vim.api.nvim_win_text_height(file_window, {}).all,
        #records,
        moment .. " screen rows of the file's 3 records:"
      )

      -- `zl` scrolls the view sideways only when 'wrap' is off (`:help zl`);
      -- a character scrolled off the window is at row 0 (`:help screenpos()`).
      type_keys("40zl")
      assert_eq(
        vim.fn.screenpos(file_window, 2, 1).row,
        0,
        moment .. " after 40zl, screen row of the first character of record 2:"
      )
      local scrolled_in = vim.fn.screenpos(file_window, 2, 41)
      assert_deep_eq(
        { scrolled_in.row, scrolled_in.col },
        { window.winrow + 1, window.wincol },
        moment .. " after 40zl, screen row and column of character 41 of record 2:"
      )
      type_keys("0")

      local preview_window = open_preview()
      wait_for_preview_lines(preview_window, formatted_lines(wide_record))
      assert_eq(vim.wo[file_window].wrap, false, moment .. " with the preview open, the file's window, wrap:")
      assert_eq(
        vim.api.nvim_win_text_height(file_window, {}).all,
        #records,
        moment .. " with the preview open, screen rows of the file's 3 records:"
      )
      close_the_preview(preview_window, "<leader>jr in the file", moment .. " closed with <leader>jr in the file,")
      _J.run_scheduled_callbacks()

      -- A split copies the file's window's local and global values, and a
      -- buffer new to a window takes the global ones (`:help local-options`).
      vim.cmd("split")
      local split_window = vim.api.nvim_get_current_win()
      edit_a_new_file(".txt", { wide_text }, "text", moment .. " in a window split off the file's,")
      assert_eq(vim.wo[split_window].wrap, editor_wrap, moment .. " a text file in a window split off the file's, wrap:")
      assert_eq(
        vim.api.nvim_win_text_height(split_window, {}).all > 1,
        editor_wrap,
        moment .. " a text file in a window split off the file's, its wide line takes more than one screen row:"
      )
      vim.api.nvim_win_close(split_window, true)
      vim.api.nvim_set_current_win(file_window)

      edit_a_new_file(".txt", { wide_text }, "text", moment .. " in the file's window,")
      assert_eq(vim.wo[file_window].wrap, editor_wrap, moment .. " a text file in the file's window, wrap:")
      vim.cmd.buffer(file_buffer)
      assert_eq(vim.wo[file_window].wrap, false, moment .. " the JSONL file shown again in its window, wrap:")
      assert_nothing_raised_or_printed()
    end)
  end
end)

--- The part of the lazy.nvim spec lua/andrew/plugins/treesitter.lua returns
--- that a case calls: its `config`.
---@class JsonlTreesitterPluginSpec
---@field config fun()

--- The part of the options this config's treesitter plugin gives
--- nvim-treesitter's `setup()` that a case reads: its highlight module, on,
--- and off for a buffer whenever `disable` returns true; nvim-treesitter calls
--- it with the buffer's language and number
--- (~/.local/share/nvim/lazy/nvim-treesitter/doc/nvim-treesitter.txt,
--- "disable").
---@class JsonlTreesitterSetupOptions
---@field highlight { enable: boolean, disable: fun(lang: string, bufnr: integer): boolean }

--- Sets the config's treesitter plugin up with a stand-in for
--- nvim-treesitter's `configs` module, which `-u NONE` does not load and
--- which records the options the plugin sets it up with, and runs `action`
--- with the plugin's spec and those options; then takes the stand-in and
--- the `jsonl` filetype's parser away, also when `action` raises.
---@param action fun(treesitter_plugin: JsonlTreesitterPluginSpec, setup_options: JsonlTreesitterSetupOptions)
local function with_the_config_treesitter_plugin_set_up(action)
  local real_configs = package.loaded["nvim-treesitter.configs"]
  ---@type JsonlTreesitterSetupOptions?
  local setup_options = nil
  package.loaded["nvim-treesitter.configs"] = {
    ---@param user_data JsonlTreesitterSetupOptions
    setup = function(user_data)
      setup_options = user_data
    end,
  }

  local ok, err = pcall(function()
    ---@type JsonlTreesitterPluginSpec
    local treesitter_plugin = dofile(_J.checkout .. "/lua/andrew/plugins/treesitter.lua")
    treesitter_plugin.config()
    _H.assert_true(setup_options ~= nil, "the treesitter plugin set nvim-treesitter up")
    ---@cast setup_options -nil
    action(treesitter_plugin, setup_options)
  end)
  package.loaded["nvim-treesitter.configs"] = real_configs
  -- `register()` can only be overridden (`:help vim.treesitter.language.register()`).
  vim.treesitter.language.register("jsonl", "jsonl")
  if not ok then
    error(err, 0)
  end
end

test("the config's treesitter plugin registers the json parser for the jsonl filetype, and its highlight guard leaves a small JSONL file, one of 20,000 records and one of 1.5 MB coloured, and one of a record or a byte more uncoloured", function()
  open_jsonl_file({ '{"id":1}' }, 1)
  -- Nothing but the treesitter plugin registers it (`:help
  -- vim.treesitter.language.get_lang()`: a filetype with none is its own).
  assert_eq(
    vim.treesitter.language.get_lang("jsonl"),
    "jsonl",
    "parser of the jsonl filetype before the treesitter plugin is set up:"
  )
  forget_errors_and_messages()

  ---@param _ JsonlTreesitterPluginSpec
  ---@param setup_options JsonlTreesitterSetupOptions
  with_the_config_treesitter_plugin_set_up(function(_, setup_options)
    assert_eq(
      vim.treesitter.language.get_lang("jsonl"),
      "json",
      "parser of the jsonl filetype once the treesitter plugin is set up:"
    )
    assert_eq(setup_options.highlight.enable, true, "highlight module on:")

    --- One record which, with its newline, is `byte_count` bytes on disk.
    ---@param byte_count integer
    ---@return string[]
    local function one_record_of_file_bytes(byte_count)
      return { '{"s":"' .. ("x"):rep(byte_count - #'{"s":""}\n') .. '"}' }
    end
    -- The guard's `1.5 * 1024 * 1024` bytes, as a whole number.
    local guard_bytes = 1572864
    ---@type { name: string, records: string[], bytes?: integer, uncoloured: boolean }[]
    local files = {
      { name = "a small JSONL file", records = { '{"id":1}', '{"id":2}' }, uncoloured = false },
      { name = "a JSONL file of 20,000 records", records = records_of_ids(20000), uncoloured = false },
      { name = "a JSONL file of 20,001 records", records = records_of_ids(20001), uncoloured = true },
      {
        name = "a JSONL file of 1.5 MB",
        records = one_record_of_file_bytes(guard_bytes),
        bytes = guard_bytes,
        uncoloured = false,
      },
      {
        name = "a JSONL file of 1.5 MB and a byte",
        records = one_record_of_file_bytes(guard_bytes + 1),
        bytes = guard_bytes + 1,
        uncoloured = true,
      },
    }
    for _, file in ipairs(files) do
      open_jsonl_file(file.records, 1)
      local buffer = vim.api.nvim_get_current_buf()
      if file.bytes then
        assert_eq(vim.fn.getfsize(vim.api.nvim_buf_get_name(buffer)), file.bytes, file.name .. ", bytes on disk:")
      end
      assert_eq(setup_options.highlight.disable("json", buffer), file.uncoloured, file.name .. ", highlighting off:")
    end
    assert_nothing_raised_or_printed()
  end)
end)

test("opened with a record source over a buffer of prose, which makes line 3 record 30 of 340, the preview opens directly to the right of that buffer's window and shows record 30's JSON text from the source, formatted, under the title `record 30 of 340` and that text's size, never `· not valid JSON`, and nothing is raised or printed", function()
  local record = '{"name":"thirty","tags":["a","b"],"n":1.0}'
  local prose_window, source = open_prose_with_a_record_source(record)
  -- A window to the right of the prose buffer's window, so that a preview
  -- opened at the editor's right edge, or beside any window but the prose
  -- buffer's, has another layout.
  local other_window = vim.api.nvim_open_win(vim.api.nvim_create_buf(true, false), false, { split = "right", win = prose_window })
  local window_count_before = #vim.api.nvim_tabpage_list_wins(0)
  forget_errors_and_messages()

  local preview_window = _J.window_added_by("toggle", function()
    require("andrew.jsonl.record_preview").toggle(source)
  end)

  assert_eq(#vim.api.nvim_tabpage_list_wins(0), window_count_before + 1, "window count:")
  assert_windows_side_by_side({ prose_window, preview_window, other_window }, "opened with the record source,")
  wait_for_preview_lines(preview_window, formatted_lines(record))
  assert_eq(title_in_winbar(preview_window), "record 30 of 340 · 42 B", "title:")
  assert_nothing_raised_or_printed()
end)

test("with a record source that answers none on the lines between its records, the preview opened on such a line raises nothing and a move onto a record shows it; a move onto none, and from there back onto the record shown, fetches no record, starts no request and leaves the lines, their change count and the title as they were; a move onto another record shows that one", function()
  ---@type table<integer, string>
  local text_of_record = {
    [12] = '{"turn":"first"}',
    [13] = '{"turn":"second","steps":2}',
    [14] = '{"turn":"third"}',
  }
  local prose_window, source, source_calls = open_prose_with_lines_of_no_record(text_of_record)
  forget_errors_and_messages()

  ---@type integer
  local preview_window
  local requests = _J.count_worker_requests_during(function()
    preview_window = _J.window_added_by("toggle", function()
      require("andrew.jsonl.record_preview").toggle(source)
    end)
  end)
  _J.wait_for_every_request_to_return(requests)
  assert_nothing_raised_or_printed()

  move_in_the_file("j")
  wait_for_preview_lines(preview_window, formatted_lines(text_of_record[13]))
  assert_eq(title_in_winbar(preview_window), "record 13 of 340 · 27 B", "after the move onto record 13, title:")

  --- Moves the cursor with `keys` onto `cursor`, a line of none or of the
  --- record shown, and asserts that the move fetched no record, started no
  --- request and left the preview as it was, once every request returned.
  ---@param keys string
  ---@param cursor integer[]
  ---@param moment string
  local function assert_move_does_no_work(keys, cursor, moment)
    assert_fetches_nothing_and_leaves_the_preview(preview_window, source_calls, function()
      move_in_the_file(keys)
    end, moment)
    assert_deep_eq(vim.api.nvim_win_get_cursor(prose_window), cursor, moment .. " cursor:")
  end

  assert_move_does_no_work("j", { 4, 0 }, "after the move from record 13 onto none,")

  move_in_the_file("j")
  wait_for_preview_lines(preview_window, formatted_lines(text_of_record[14]))
  assert_eq(title_in_winbar(preview_window), "record 14 of 340 · 16 B", "after the move onto record 14, title:")

  assert_move_does_no_work("k", { 4, 0 }, "after the move from record 14 onto none,")
  assert_move_does_no_work("j", { 5, 0 }, "after the move from none back onto record 14,")
  assert_nothing_raised_or_printed()
end)

test("with focus moved into the preview's window, <leader>jr closes the preview and opens no window, also with another window below the preview: focus is in the file's window, on the same record and column, in Normal mode; it is mapped there local to the preview's buffer with the description it has in the JSONL buffer, and afterwards <leader>jr in the file opens a preview as on a fresh file; nothing is raised or printed", function()
  for _, route in ipairs({ "with only the file and the preview open", "with another window below the preview" }) do
    local records = { '{"id":1}', '{"name":"second","tags":["a","b"]}', '{"id":3}' }
    local file_window, file_buffer, preview_window = open_file_with_preview_shown(records, 2)
    put_the_cursor_in_column_5_of_record_2(file_window)
    local mappings_in_the_file = mappings_beginning_with_leader_j()
    ---@type integer[]
    local windows_left = { file_window }
    if route == "with another window below the preview" then
      windows_left[2] = open_a_window_below_the_preview(preview_window)
    end
    enter_the_preview(preview_window)
    local mappings_in_the_preview = mappings_beginning_with_leader_j()
    forget_errors_and_messages()

    type_keys("<leader>jr")

    assert_deep_eq(vim.api.nvim_list_wins(), windows_left, route .. ", windows after <leader>jr in the preview:")
    assert_focus_in_the_file(file_window, file_buffer, { 2, 5 }, route .. ", after <leader>jr in the preview,")
    _J.run_scheduled_callbacks()
    assert_deep_eq(
      vim.api.nvim_list_wins(),
      windows_left,
      route .. ", once every scheduled callback has run, windows after <leader>jr in the preview:"
    )
    assert_focus_in_the_file(
      file_window,
      file_buffer,
      { 2, 5 },
      route .. ", once every scheduled callback has run, after <leader>jr in the preview,"
    )
    -- The preview's buffer binds both keys the file binds, each with the
    -- description it has there.
    assert_deep_eq(mappings_in_the_preview, mappings_in_the_file, route .. ", mappings beginning with <leader>j in the preview:")
    assert_deep_eq(mappings_in_the_preview, leader_j_mappings_of_a_jsonl_buffer, route .. ", mappings in the preview:")
    assert_nothing_raised_or_printed()
    if route == "with only the file and the preview open" then
      assert_preview_opens_as_on_a_fresh_file(file_window, file_buffer, records, "record 3 of 3 · 8 B", route .. ", reopened,")
    end
  end
end)

--- Writes `records` to `path`, or to a new temporary JSONL file, and edits it
--- in a window split off the current one to its right, which becomes the
--- current window, with the cursor on record `cursor_record`. `:rightbelow`,
--- since 'splitright' is off (`:help :rightbelow`). Asserts that its filetype
--- is detected as `jsonl`: a second file without `<leader>jr` would let a
--- case pass for the wrong reason. Returns its window.
---@param records string[]
---@param cursor_record integer
---@param path? string
---@return integer second_window
local function open_a_second_jsonl_file_to_the_right(records, cursor_record, path)
  path = path or vim.fn.tempname() .. ".jsonl"
  vim.fn.writefile(records, path)
  vim.cmd("rightbelow vsplit " .. vim.fn.fnameescape(path))
  assert_eq(vim.bo.filetype, "jsonl", "filetype of the second JSONL file:")
  vim.api.nvim_win_set_cursor(0, { cursor_record, 0 })
  return vim.api.nvim_get_current_win()
end

--- Presses `<leader>jr` in `first_window`, then in `second_window`, waits
--- for each preview to show its file's record, `first_record` and
--- `second_record`, and asserts the four windows side by side, each preview
--- directly to the right of its file. Returns the two previews' windows.
---@param first_window integer
---@param first_record string
---@param second_window integer
---@param second_record string
---@return integer first_preview
---@return integer second_preview
local function open_a_preview_in_each(first_window, first_record, second_window, second_record)
  vim.api.nvim_set_current_win(first_window)
  local first_preview = open_preview()
  wait_for_preview_lines(first_preview, formatted_lines(first_record))
  vim.api.nvim_set_current_win(second_window)
  local second_preview = open_preview()
  wait_for_preview_lines(second_preview, formatted_lines(second_record))
  assert_windows_side_by_side({ first_window, first_preview, second_window, second_preview }, "with both previews open,")
  return first_preview, second_preview
end

--- Runs `action` and waits until the preview in `preview_window` shows
--- exactly `expected` and every formatting request the action started has
--- returned; asserts that it started exactly one formatting request and that
--- the title is exactly `title`. The wait is inside the count: a second
--- request started when the first result is written is counted too.
---@param preview_window integer
---@param action fun()
---@param expected string[]
---@param title string
---@param moment string when, for the failure message
local function assert_one_request_shows(preview_window, action, expected, title, moment)
  local requests = _J.count_worker_requests_during(function()
    action()
    wait_for_preview_lines(preview_window, expected, nil, moment)
  end)
  _J.wait_for_every_request_to_return(requests)
  assert_eq(requests.started, 1, moment .. " formatting requests started:")
  assert_eq(title_in_winbar(preview_window), title, moment .. " title:")
end

--- Of two JSONL files side by side, each with its preview open, runs
--- `action` in `file_window` and asserts with `assert_one_request_shows`
--- that it shows exactly `expected` under exactly `title` in
--- `preview_window`, starting exactly one formatting request, and that the
--- other file's preview, in `other_preview_window`, and the windows are as
--- they were once every request has returned. Use an action that changes
--- the record or form the preview shows: one that changes nothing would
--- pass the wait at once.
---@param file_window integer
---@param action fun()
---@param preview_window integer
---@param expected string[]
---@param title string
---@param other_preview_window integer
---@param moment string when, for the failure message
local function assert_only_its_preview_changes(
  file_window,
  action,
  preview_window,
  expected,
  title,
  other_preview_window,
  moment
)
  vim.api.nvim_set_current_win(file_window)
  -- Entering the window fires its file's follow, which may defer work.
  _J.run_scheduled_callbacks()
  local other_preview = preview_as_shown(other_preview_window)
  local layout = vim.fn.winlayout()
  assert_one_request_shows(preview_window, action, expected, title, moment)
  assert_preview_as_it_was(other_preview_window, other_preview, moment .. " the other file's preview,")
  assert_deep_eq(vim.fn.winlayout(), layout, moment .. " layout:")
end

test("with two JSONL files side by side, <leader>jr in each opens a preview of its own directly to the right of that file, on the record under its cursor; a move in one changes only that file's preview, and <leader>jr in one closes only that file's preview, the other staying beside its file and following its cursor; nothing is raised or printed", function()
  local first_records = { '{"a":1}', '{"a":2,"name":"second of the first file"}', '{"a":3}' }
  local second_records =
    { '{"b":1}', '{"b":2,"name":"second of the second file"}', '{"b":3,"name":"third of the second file"}', '{"b":4}' }
  local first_window = open_jsonl_file(first_records, 2)
  local second_window = open_a_second_jsonl_file_to_the_right(second_records, 3)
  vim.api.nvim_set_current_win(first_window)
  forget_errors_and_messages()

  local first_preview = open_preview()

  assert_windows_side_by_side({ first_window, first_preview, second_window }, "after <leader>jr in the first file,")
  wait_for_preview_lines(first_preview, formatted_lines(first_records[2]))
  assert_eq(record_and_count_in_title(first_preview), "record 2 of 3", "title of the first file's preview:")
  assert_eq(vim.api.nvim_get_current_win(), first_window, "after <leader>jr in the first file, current window:")

  vim.api.nvim_set_current_win(second_window)
  local second_preview = open_preview()

  assert_windows_side_by_side(
    { first_window, first_preview, second_window, second_preview },
    "after <leader>jr in the second file,"
  )
  wait_for_preview_lines(second_preview, formatted_lines(second_records[3]))
  assert_eq(record_and_count_in_title(second_preview), "record 3 of 4", "title of the second file's preview:")
  assert_eq(vim.api.nvim_get_current_win(), second_window, "after <leader>jr in the second file, current window:")
  wait_for_preview_lines(first_preview, formatted_lines(first_records[2]))
  assert_eq(
    record_and_count_in_title(first_preview),
    "record 2 of 3",
    "after <leader>jr in the second file, title of the first file's preview:"
  )

  assert_only_its_preview_changes(
    first_window,
    function()
      move_in_the_file("k")
    end,
    first_preview,
    formatted_lines(first_records[1]),
    "record 1 of 3 · 7 B",
    second_preview,
    "after the move to record 1 in the first file,"
  )
  assert_only_its_preview_changes(
    second_window,
    function()
      move_in_the_file("k")
    end,
    second_preview,
    formatted_lines(second_records[2]),
    "record 2 of 4 · 42 B",
    first_preview,
    "after the move to record 2 in the second file,"
  )

  vim.api.nvim_set_current_win(first_window)
  _J.run_scheduled_callbacks()
  local second_preview_before_the_close = preview_as_shown(second_preview)

  close_the_preview(first_preview, "<leader>jr in the file", "after <leader>jr in the first file again,")
  _J.run_scheduled_callbacks()

  assert_windows_side_by_side(
    { first_window, second_window, second_preview },
    "after <leader>jr in the first file again,"
  )
  assert_preview_as_it_was(
    second_preview,
    second_preview_before_the_close,
    "after <leader>jr in the first file again, the second file's preview,"
  )
  assert_eq(vim.api.nvim_get_current_win(), first_window, "after <leader>jr in the first file again, current window:")

  vim.api.nvim_set_current_win(second_window)
  move_in_the_file("G")
  wait_for_preview_lines(second_preview, formatted_lines(second_records[4]))
  assert_eq(
    record_and_count_in_title(second_preview),
    "record 4 of 4",
    "after the move to record 4 in the second file, title:"
  )

  close_the_preview(second_preview, "<leader>jr in the file", "after <leader>jr in the second file again,")
  _J.run_scheduled_callbacks()

  assert_windows_side_by_side({ first_window, second_window }, "after <leader>jr in the second file again,")
  assert_nothing_raised_or_printed()
end)

test("two JSONL files of the same name in two directories can both have a preview open, each directly to the right of its file and showing its record, its buffer named after its own file; nothing is raised or printed", function()
  local first_record, second_record = '{"directory":"first"}', '{"directory":"second"}'
  local first_window = open_jsonl_file({ first_record }, 1, _F.make_tmp_dir() .. "/events.jsonl")
  local second_window = open_a_second_jsonl_file_to_the_right({ second_record }, 1, _F.make_tmp_dir() .. "/events.jsonl")
  forget_errors_and_messages()

  local first_preview, second_preview = open_a_preview_in_each(first_window, first_record, second_window, second_record)
  wait_for_preview_lines(first_preview, formatted_lines(first_record))
  for _, file in ipairs({
    { which = "first", window = first_window, preview = first_preview },
    { which = "second", window = second_window, preview = second_preview },
  }) do
    ---@type string
    local file_name = vim.api.nvim_buf_get_name(vim.api.nvim_win_get_buf(file.window))
    assert_eq(
      vim.api.nvim_buf_get_name(vim.api.nvim_win_get_buf(file.preview)),
      file_name .. " [record]",
      "name of the " .. file.which .. " file's preview's buffer:"
    )
  end

  close_the_preview(second_preview, "<leader>jr in the file", "after <leader>jr in the second file again,")
  vim.api.nvim_set_current_win(first_window)
  close_the_preview(first_preview, "<leader>jr in the file", "after <leader>jr in the first file again,")
  _J.run_scheduled_callbacks()
  assert_windows_side_by_side({ first_window, second_window }, "with both previews closed,")
  assert_nothing_raised_or_printed()
end)

test("a result arriving for one file's preview after the other file's preview has shown its record is written into its own preview only: the other's lines, change count and title are as they were once it has returned", function()
  local first_records = { record_of_several_megabytes(), '{"a":2}' }
  local second_records = { '{"b":1}', '{"b":2}' }
  local first_window = open_jsonl_file(first_records, 1)
  local second_window = open_a_second_jsonl_file_to_the_right(second_records, 1)
  vim.api.nvim_set_current_win(first_window)
  forget_errors_and_messages()
  ---@type integer
  local first_preview
  ---@type integer
  local second_preview

  local requests = _J.count_worker_requests_during(function()
    first_preview = open_preview()
    vim.api.nvim_set_current_win(second_window)
    second_preview = open_preview()
  end)
  wait_for_preview_lines(second_preview, formatted_lines(second_records[1]))

  _H.assert_false(
    has_winbar(first_preview),
    "the first file's preview has a title when the second file's showed its record:"
  )
  assert_the_late_result_writes_nothing(
    second_preview,
    requests,
    "after <leader>jr in the first file and then in the second, the second file's preview,"
  )
  wait_for_many_preview_lines(first_preview, formatted_lines(first_records[1]))
  assert_eq(record_and_count_in_title(first_preview), "record 1 of 2", "title of the first file's preview:")
  assert_windows_side_by_side(
    { first_window, first_preview, second_window, second_preview },
    "once the first file's result has returned,"
  )
  assert_eq(vim.api.nvim_get_current_win(), second_window, "current window:")
  assert_nothing_raised_or_printed()
end)

test("in a JSONL buffer <leader>cp is not mapped, before or after the preview opens, and with no `jq` on PATH <leader>jr opens the preview beside the file and shows the record under the cursor formatted under its title; nothing is raised or printed", function()
  local record = '{"b":1,"a":[1,2.50,1e-3]}'
  local file_window = open_jsonl_file({ record, '{"id":2}' }, 1)
  forget_errors_and_messages()
  _H.assert_true(
    next(vim.fn.maparg("<leader>cp", "n", false, true)) == nil,
    "<leader>cp is mapped in the JSONL buffer before the preview opens"
  )

  local real_path = vim.env.PATH
  -- A directory with nothing in it: `:help executable()` searches $PATH.
  vim.env.PATH = _F.make_tmp_dir()
  -- $PATH is put back also when an assertion fails, so the later cases find
  -- what they run.
  local ran, error_raised = pcall(function()
    -- Otherwise the case would pass with `jq` still at hand.
    assert_eq(vim.fn.executable("jq"), 0, "`jq` found on PATH:")
    local preview_window = open_preview()
    wait_for_preview_lines(preview_window, formatted_lines(record))
    assert_eq(title_in_winbar(preview_window), ("record 1 of 2 · %d B"):format(#record), "title:")
    assert_preview_beside_the_file(file_window, preview_window, "with no `jq` on PATH,")
    _H.assert_true(
      next(vim.fn.maparg("<leader>cp", "n", false, true)) == nil,
      "<leader>cp is mapped in the JSONL buffer after the preview opens"
    )
  end)
  vim.env.PATH = real_path
  if not ran then
    error(error_raised, 0)
  end
  assert_nothing_raised_or_printed()
end)

-- Under `-u NONE` the default colourscheme gives `@number`, `@boolean` and
-- `Normal` one colour: give the five groups the preview's highlight groups
-- link to five colours that differ from each other and from `Normal`'s, so
-- that a colour on screen names one group.
---@type table<string, string>
local COLOUR_OF_LINK_TARGET = {
  ["@property"] = "#e06c75",
  ["@string"] = "#98c379",
  ["@number"] = "#d19a66",
  ["@boolean"] = "#c678dd",
  DiagnosticInfo = "#61afef",
}
--- Gives the groups the preview's highlight groups link to the colours this
--- spec compares against.
local function give_link_targets_the_spec_colours()
  for group, colour in pairs(COLOUR_OF_LINK_TARGET) do
    vim.api.nvim_set_hl(0, group, { fg = colour })
  end
end
give_link_targets_the_spec_colours()

-- The highlight group the preview colours each token kind with.
---@type table<JsonTokenKind, string>
local PREVIEW_HIGHLIGHT_GROUP_OF_KIND = {
  key = "JsonlRecordKey",
  string = "JsonlRecordString",
  number = "JsonlRecordNumber",
  literal = "JsonlRecordLiteral",
  trimmed = "JsonlRecordTrimmed",
}
-- The highlight groups the preview colours with.
---@type string[]
local PREVIEW_HIGHLIGHT_GROUPS = vim.tbl_values(PREVIEW_HIGHLIGHT_GROUP_OF_KIND)

-- The groups read off the screen where a line taller than the window is on
-- it: the preview's five, and `NonText`, in which Neovim draws `@@@` at the
-- end of the line's last row (`:help 'display'`) and `<<<` at the start of
-- its first once the window is scrolled within the line (`:help
-- 'smoothscroll'`).
---@type string[]
local PREVIEW_HIGHLIGHT_GROUPS_AND_NON_TEXT = vim.list_extend({ "NonText" }, PREVIEW_HIGHLIGHT_GROUPS)

--- Asserts that `group` exists and is a link to `link`, and that it resolves
--- to `colour`. `create = false`, since asking for a group that does not
--- exist would otherwise define it (`:help nvim_get_hl()`).
---@param group string
---@param link string
---@param colour? string the colour, `#rrggbb`, it resolves to; the colour this spec gives `link` when nil
local function assert_group_links_to(group, link, colour)
  assert_deep_eq(vim.api.nvim_get_hl(0, { name = group, create = false }), { link = link }, group .. ":")
  assert_eq(
    vim.api.nvim_get_hl(0, { name = group, link = false, create = false }).fg,
    tonumber((colour or COLOUR_OF_LINK_TARGET[link]):sub(2), 16),
    ("colour %s resolves to:"):format(group)
  )
end

--- The record preview's `HIGHLIGHT_OF_TOKEN_KIND`, once asserted to be a
--- table.
---@return table<JsonTokenKind, JsonlTokenKindHighlight>
local function record_preview_highlight_of_token_kind()
  local highlight_of_token_kind = require("andrew.jsonl.record_preview").HIGHLIGHT_OF_TOKEN_KIND
  _H.assert_true(type(highlight_of_token_kind) == "table", "the record preview has a table HIGHLIGHT_OF_TOKEN_KIND:")
  return highlight_of_token_kind
end

--- `assert_nothing_raised_or_printed`, once the event loop has run, timers
--- included: an error in the redraw hook is reported only when the loop next
--- polls for events, after the scheduled callbacks `run_scheduled_callbacks`
--- waits for have run (observed), and a timer fires only on such a poll
--- (`:help vim.defer_fn()`, `:help vim.wait()`), so waiting for one lets the
--- error be reported first.
local function assert_redraws_raised_nothing_or_printed()
  _J.run_scheduled_callbacks()
  local has_timer_fired = false
  vim.defer_fn(function()
    has_timer_fired = true
  end, 0)
  vim.wait(_J.RESULT_LIMIT_MS, function()
    return has_timer_fired
  end)
  assert_nothing_raised_or_printed()
end

--- Asserts that bytes `first_byte` to `last_byte` of line `line_number` of
--- `window` are on screen (`:help screenpos()` gives row 0 for one that is
--- not), so that a character missing from the coloured runs is drawn in no
--- colour, not off screen.
---@param window integer
---@param line_number integer
---@param first_byte integer
---@param last_byte integer
---@param what string the line and when, for the failure message
local function assert_bytes_on_screen(window, line_number, first_byte, last_byte, what)
  for byte = first_byte, last_byte do
    _H.assert_true(
      vim.fn.screenpos(window, line_number, byte).row > 0,
      ("%s, byte %d of the line is on screen:"):format(what, byte)
    )
  end
end

---@class JsonlRecordColouredOnScreen
---@field lines string[] the preview's lines for the record
---@field coloured string[] every coloured run of them, as `_J.coloured_text_on_screen` gives it

--- Asserts, for each of `shown_records` in turn, that the preview shows its
--- lines and, after a redraw, exactly its coloured runs: the first is the
--- record the preview shows already, each next one the record below it,
--- reached by `j` in the file. The list of runs is compared whole, so a
--- character in none of them (a comma, a colon, a brace) is pinned as
--- uncoloured.
---@param preview_window integer
---@param groups string[]
---@param shown_records JsonlRecordColouredOnScreen[]
local function assert_records_coloured(preview_window, groups, shown_records)
  for record_number, shown in ipairs(shown_records) do
    if record_number > 1 then
      move_in_the_file("j")
    end
    wait_for_preview_lines(preview_window, shown.lines)

    vim.cmd.redraw()

    assert_deep_eq(
      _J.coloured_text_on_screen(preview_window, groups),
      shown.coloured,
      ("coloured text of record %d:"):format(record_number)
    )
  end
end

--- Waits, at most `RESULT_LIMIT_MS`, for `preview_window` to show `lines`
--- and returns the coloured text a `:redraw` draws them with, made and
--- read in the call of the waiting condition that first finds them: a
--- body is written only while `vim.wait()` runs, which calls the
--- condition again after each event it processes (`:help vim.wait()`),
--- so the read is the first redraw that draws the lines, never a later
--- one.
---@param preview_window integer
---@param lines string[]
---@return string[] coloured
local function coloured_in_the_first_redraw_of(preview_window, lines)
  ---@type string[]?
  local coloured = nil
  wait_for_preview_lines(preview_window, lines, function()
    vim.cmd.redraw()
    coloured = _J.coloured_text_on_screen(preview_window, PREVIEW_HIGHLIGHT_GROUPS)
  end)
  return assert(coloured)
end

--- Asserts that the preview shows `lines` and, in the first redraw that
--- draws them, draws no character of them in a colour, none with any of the
--- five highlight groups, while every byte of each is on screen, so that the
--- empty list of coloured runs is not empty because the text is off screen.
---@param preview_window integer
---@param lines string[]
---@param what string the text and its record, for the failure message
local function assert_lines_shown_uncoloured(preview_window, lines, what)
  local coloured = coloured_in_the_first_redraw_of(preview_window, lines)

  for line_number, line in ipairs(lines) do
    assert_bytes_on_screen(preview_window, line_number, 1, #line, ("%s, line %d"):format(what, line_number))
  end
  assert_deep_eq(coloured, {}, what .. ", coloured text:")
end

test('with the preview showing {"name":"second","id":2}, after a redraw "name" and "id", quotes included, are drawn with JsonlRecordKey, a link to @property in its colour, and no other character of the preview is drawn with it: "second" is drawn as a string, 2 as a number and nothing else is coloured; nothing is raised or printed', function()
  open_jsonl_file({ '{"id":1}', '{"name":"second","id":2}', '{"id":3}' }, 2)
  forget_errors_and_messages()
  local preview_window = open_preview()
  assert_group_links_to("JsonlRecordKey", "@property")
  wait_for_preview_lines(preview_window, { "{", '  "name": "second",', '  "id": 2', "}" })

  vim.cmd.redraw()

  assert_deep_eq(
    _J.coloured_text_on_screen(preview_window, { "JsonlRecordKey", "JsonlRecordString", "JsonlRecordNumber" }),
    {
      'line 2: "name" in JsonlRecordKey',
      'line 2: "second" in JsonlRecordString',
      'line 3: "id" in JsonlRecordKey',
      "line 3: 2 in JsonlRecordNumber",
    },
    "coloured text of the preview:"
  )
  assert_redraws_raised_nothing_or_printed()
end)

test('string values are drawn with JsonlRecordString, a link to @string in its colour: the value of a member, each item of an array but not the comma between them, "12", "true" and "" whole, and a record that is one string; keys stay drawn with JsonlRecordKey; nothing is raised or printed', function()
  open_jsonl_file({ '{"name":"second"}', '{"tags":["a","b"]}', '{"count":"12","flag":"true","empty":""}', '"hello"' }, 1)
  forget_errors_and_messages()
  local preview_window = open_preview()
  assert_group_links_to("JsonlRecordString", "@string")
  assert_records_coloured(preview_window, { "JsonlRecordKey", "JsonlRecordString" }, {
    {
      lines = { "{", '  "name": "second"', "}" },
      coloured = { 'line 2: "name" in JsonlRecordKey', 'line 2: "second" in JsonlRecordString' },
    },
    {
      lines = { "{", '  "tags": [', '    "a",', '    "b"', "  ]", "}" },
      coloured = {
        'line 2: "tags" in JsonlRecordKey',
        'line 3: "a" in JsonlRecordString',
        'line 4: "b" in JsonlRecordString',
      },
    },
    {
      lines = { "{", '  "count": "12",', '  "flag": "true",', '  "empty": ""', "}" },
      coloured = {
        'line 2: "count" in JsonlRecordKey',
        'line 2: "12" in JsonlRecordString',
        'line 3: "flag" in JsonlRecordKey',
        'line 3: "true" in JsonlRecordString',
        'line 4: "empty" in JsonlRecordKey',
        'line 4: "" in JsonlRecordString',
      },
    },
    { lines = { '"hello"' }, coloured = { 'line 1: "hello" in JsonlRecordString' } },
  })
  assert_redraws_raised_nothing_or_printed()
end)

test("numbers are drawn with JsonlRecordNumber, a link to @number in its colour: 12, -1.5e-3 and a 20-digit integer whole, sign, fraction and exponent included, but not the comma after them, each item of [1,2,3], and a record that is one number; keys stay drawn with JsonlRecordKey; nothing is raised or printed", function()
  open_jsonl_file({ '{"n":12,"x":-1.5e-3,"big":12345678901234567890}', "[1,2,3]", "42" }, 1)
  forget_errors_and_messages()
  local preview_window = open_preview()
  assert_group_links_to("JsonlRecordNumber", "@number")
  assert_records_coloured(preview_window, { "JsonlRecordKey", "JsonlRecordNumber" }, {
    {
      lines = { "{", '  "n": 12,', '  "x": -1.5e-3,', '  "big": 12345678901234567890', "}" },
      coloured = {
        'line 2: "n" in JsonlRecordKey',
        "line 2: 12 in JsonlRecordNumber",
        'line 3: "x" in JsonlRecordKey',
        "line 3: -1.5e-3 in JsonlRecordNumber",
        'line 4: "big" in JsonlRecordKey',
        "line 4: 12345678901234567890 in JsonlRecordNumber",
      },
    },
    {
      lines = { "[", "  1,", "  2,", "  3", "]" },
      coloured = {
        "line 2: 1 in JsonlRecordNumber",
        "line 3: 2 in JsonlRecordNumber",
        "line 4: 3 in JsonlRecordNumber",
      },
    },
    { lines = { "42" }, coloured = { "line 1: 42 in JsonlRecordNumber" } },
  })
  assert_redraws_raised_nothing_or_printed()
end)

test("true, false and null are drawn with JsonlRecordLiteral, a link to @boolean in its colour: each of them whole as the value of a member, but not the comma after it, each item of [true,null], and a record that is null; keys stay drawn with JsonlRecordKey; nothing is raised or printed", function()
  open_jsonl_file({ '{"t":true,"f":false,"z":null}', "[true,null]", "null" }, 1)
  forget_errors_and_messages()
  local preview_window = open_preview()
  assert_group_links_to("JsonlRecordLiteral", "@boolean")
  assert_records_coloured(preview_window, { "JsonlRecordKey", "JsonlRecordLiteral" }, {
    {
      lines = { "{", '  "t": true,', '  "f": false,', '  "z": null', "}" },
      coloured = {
        'line 2: "t" in JsonlRecordKey',
        "line 2: true in JsonlRecordLiteral",
        'line 3: "f" in JsonlRecordKey',
        "line 3: false in JsonlRecordLiteral",
        'line 4: "z" in JsonlRecordKey',
        "line 4: null in JsonlRecordLiteral",
      },
    },
    {
      lines = { "[", "  true,", "  null", "]" },
      coloured = { "line 2: true in JsonlRecordLiteral", "line 3: null in JsonlRecordLiteral" },
    },
    { lines = { "null" }, coloured = { "line 1: null in JsonlRecordLiteral" } },
  })
  assert_redraws_raised_nothing_or_printed()
end)

test("the marker line of a trimmed array is drawn with JsonlRecordTrimmed, a link to DiagnosticInfo in its colour, as one run from the … to the end of the line but not its indentation or the ] below it: `… 5 more items`, `… 1 more item` and `… 9,980 more items`, each seen with the preview scrolled to the end of its record; nothing is raised or printed", function()
  local shown_items = json_formatter.DEFAULT_LIMITS.array_items
  -- `[`, the items shown, then the marker line.
  local marker_line = shown_items + 2
  ---@type { record: string, marker: string }[]
  local trimmed_arrays = {
    { record = record_trimmed_in_one_place(), marker = "… 5 more items" },
    { record = _J.json_array_of_numbers(shown_items + 1), marker = "… 1 more item" },
    { record = _J.json_array_of_numbers(shown_items + 9980), marker = "… 9,980 more items" },
  }
  ---@type string[]
  local records = {}
  for record_number, trimmed in ipairs(trimmed_arrays) do
    records[record_number] = trimmed.record
  end
  open_jsonl_file(records, 1)
  forget_errors_and_messages()
  local preview_window = open_preview()
  assert_group_links_to("JsonlRecordTrimmed", "DiagnosticInfo")

  for record_number, trimmed in ipairs(trimmed_arrays) do
    if record_number > 1 then
      move_in_the_file("j")
    end
    local lines = formatted_lines(trimmed.record)
    wait_for_preview_lines(preview_window, lines)
    -- The marker sits behind indentation, so that its uncoloured indentation
    -- is seen, and is the last line but the `]`.
    assert_deep_eq(
      { lines[marker_line], lines[marker_line + 1], #lines },
      { "  " .. trimmed.marker, "]", marker_line + 1 },
      ("record %d, its marker line, the line below it and its line count:"):format(record_number)
    )
    -- The marker line is below the preview's window until the preview is
    -- scrolled to its end: each record is shown from its first line.
    scroll_the_preview_to_its_end(preview_window, #lines, ("record %d,"):format(record_number))

    vim.cmd.redraw()

    -- Every item from the first line shown on is drawn as a number, then the
    -- marker as one run: the comparison is whole, so a marker split, cut
    -- short, coloured from its indentation or not on screen fails it.
    ---@type string[]
    local expected = {}
    for line = vim.fn.line("w0", preview_window), shown_items + 1 do
      expected[#expected + 1] = ("line %d: %d in JsonlRecordNumber"):format(line, line - 1)
    end
    expected[#expected + 1] = ("line %d: %s in JsonlRecordTrimmed"):format(marker_line, trimmed.marker)
    assert_deep_eq(
      _J.coloured_text_on_screen(preview_window, { "JsonlRecordNumber", "JsonlRecordTrimmed" }),
      expected,
      ("coloured text of record %d:"):format(record_number)
    )
  end
  assert_redraws_raised_nothing_or_printed()
end)

--- What `fold_function`, `foldlevel()` or `foldclosed()`, answers for each
--- line of `window`'s buffer, asked in `window`, since both answer for the
--- current window (`:help foldlevel()`, `:help foldclosed()`); focus stays
--- where it is. `foldlevel()` is 0 where a line is in no fold, open or
--- closed, and `foldclosed()` is -1 where a line is in no closed fold.
---@param window integer
---@param fold_function fun(line: integer): integer
---@return integer[]
local function fold_answer_of_each_line(window, fold_function)
  return vim.api.nvim_win_call(window, function()
    ---@type integer[]
    local answers = {}
    for line = 1, vim.api.nvim_buf_line_count(0) do
      answers[line] = fold_function(line)
    end
    return answers
  end)
end

--- Asserts that `foldclosed()` of each line of `window`'s buffer is
--- `first_lines`: the first line of the closed fold the line is in, -1 for a
--- line in no closed fold.
---@param window integer
---@param first_lines integer[]
---@param moment string when, for the failure message
local function assert_closed_folds(window, first_lines, moment)
  assert_deep_eq(
    fold_answer_of_each_line(window, vim.fn.foldclosed),
    first_lines,
    moment .. " first line of the closed fold each line is in:"
  )
end

--- Asserts that lines `first_line` to `last_line` of the `line_count` lines
--- of `window`'s buffer are one closed fold and that no other line is in a
--- closed fold.
---@param window integer
---@param line_count integer
---@param first_line integer
---@param last_line integer
---@param moment string when, for the failure message
local function assert_one_closed_fold(window, line_count, first_line, last_line, moment)
  ---@type integer[]
  local first_lines = {}
  for line = 1, line_count do
    first_lines[line] = (line >= first_line and line <= last_line) and first_line or -1
  end
  assert_closed_folds(window, first_lines, moment)
end

--- Asserts that no line of `window`'s buffer is in a closed fold:
--- `foldclosed()` is -1 for each of them.
---@param window integer
---@param moment string when, for the failure message
local function assert_no_line_in_a_closed_fold(window, moment)
  ---@type integer[]
  local in_no_closed_fold = {}
  for line = 1, vim.api.nvim_buf_line_count(vim.api.nvim_win_get_buf(window)) do
    in_no_closed_fold[line] = -1
  end
  assert_closed_folds(window, in_no_closed_fold, moment)
end

--- Asserts that every line of `window`'s buffer but the first and the last
--- is in one closed fold, which begins on line 2, as `zM` leaves a record
--- shown on more lines than two.
---@param window integer
---@param moment string when, for the failure message
local function assert_every_line_but_the_first_and_last_in_one_closed_fold(window, moment)
  local line_count = vim.api.nvim_buf_line_count(vim.api.nvim_win_get_buf(window))
  assert_one_closed_fold(window, line_count, 2, line_count - 1, moment)
end

--- The fold level of the deepest lines of `window`'s buffer.
---@param window integer
---@return integer
local function deepest_fold_level_in(window)
  local deepest = 0
  for _, level in ipairs(fold_answer_of_each_line(window, vim.fn.foldlevel)) do
    deepest = math.max(deepest, level)
  end
  return deepest
end

--- Asserts that the deepest lines of `window`'s buffer have fold level
--- `deepest_level` and that no line of it is in a closed fold. The fold level
--- comes first: without folds, as under 'nofoldenable' or 'foldmethod'
--- manual, it is 0, and no line would be in a closed fold either.
---@param window integer
---@param deepest_level integer
---@param moment string when, for the failure message
local function assert_every_fold_open(window, deepest_level, moment)
  assert_eq(
    deepest_fold_level_in(window),
    deepest_level,
    moment .. " fold level of its deepest lines:"
  )
  assert_no_line_in_a_closed_fold(window, moment)
end

--- Asserts that focus is in `file_window`, then that the lines of
--- `preview_window`'s buffer have the fold levels `levels`, read there.
---@param file_window integer
---@param preview_window integer
---@param levels integer[]
---@param moment string what is read, for the failure message
local function assert_fold_levels_read_from_the_file(file_window, preview_window, levels, moment)
  assert_eq(
    vim.api.nvim_get_current_win(),
    file_window,
    moment .. " focus before the levels are read, in the file's window:"
  )
  assert_deep_eq(
    fold_answer_of_each_line(preview_window, vim.fn.foldlevel),
    levels,
    moment .. " fold levels of its lines:"
  )
end

--- Waits for the preview to show `lines` after a key, a move or an edit made
--- in the file's window, asserting that focus stays in the file's window,
--- with the cursor at `cursor`, before the lines show, in the call of the
--- waiting condition that first finds them, and once they show.
---@param file_window integer
---@param file_buffer integer
---@param preview_window integer
---@param cursor integer[] the cursor as `nvim_win_get_cursor()` gives it
---@param lines string[]
---@param moment string when, for the failure message
local function wait_for_preview_lines_with_focus_in_the_file(
  file_window,
  file_buffer,
  preview_window,
  cursor,
  lines,
  moment
)
  assert_focus_in_the_file(file_window, file_buffer, cursor, moment)
  wait_for_preview_lines(preview_window, lines, function()
    assert_eq(vim.api.nvim_get_current_win(), file_window, moment .. " current window when the lines first show:")
  end, moment)
  assert_focus_in_the_file(file_window, file_buffer, cursor, moment .. " once the lines show,")
end

--- Moves the cursor in the file's window to the next record, record
--- `record_number`, and waits for the preview to show `lines`, with focus in
--- the file's window throughout.
---@param file_window integer
---@param file_buffer integer
---@param preview_window integer
---@param record_number integer
---@param lines string[]
---@param moment string when, for the failure message
local function move_to_the_next_record_with_focus_in_the_file(
  file_window,
  file_buffer,
  preview_window,
  record_number,
  lines,
  moment
)
  move_in_the_file("j")
  wait_for_preview_lines_with_focus_in_the_file(
    file_window,
    file_buffer,
    preview_window,
    { record_number, 0 },
    lines,
    moment .. " after the move,"
  )
end

--- The values of the window options `names` in `window`, by name: its local
--- values with `scope` "local", as `:setlocal` writes them, or its global
--- values with "global", which a buffer new to the window and a window split
--- off it take (`:help local-options`).
---@param window integer
---@param scope "local"|"global"
---@param names string[]
---@return JsonlWindowOptionValues
local function window_option_values(window, scope, names)
  ---@type JsonlWindowOptionValues
  local values = {}
  for _, name in ipairs(names) do
    values[name] = vim.api.nvim_get_option_value(name, { win = window, scope = scope })
  end
  return values
end

--- Asserts that the preview's window has `expected` as its local values and
--- `file_values`, the file's window's global values read before the preview
--- opened, as its global values: a plain write would set the window's global
--- values too, which a window split off the preview onto another buffer
--- takes (`:help vim.wo`).
---@param preview_window integer
---@param expected JsonlWindowOptionValues
---@param file_values JsonlWindowOptionValues
local function assert_written_as_local_values_only(preview_window, expected, file_values)
  local names = vim.tbl_keys(expected)
  table.sort(names)
  local options = "'" .. table.concat(names, "' and '") .. "'"
  assert_deep_eq(
    window_option_values(preview_window, "local", names),
    expected,
    ("preview's window, %s as its local values:"):format(options)
  )
  assert_deep_eq(
    window_option_values(preview_window, "global", names),
    file_values,
    ("preview's window, %s as its global values, the file's window's:"):format(options)
  )
end

---@class JsonlFileWindowAsShown
---@field cursor integer[] its cursor
---@field first_line_on_screen integer the first line it shows
---@field lines string[] its buffer's lines
---@field change_count integer its buffer's change count (`b:changedtick`)
---@field closed integer[] `foldclosed()` of each line
---@field local_values JsonlWindowOptionValues its fold options as `:setlocal` shows them
---@field global_values JsonlWindowOptionValues its fold options as `:setglobal` shows them

--- What the file's window shows and folds by, read without moving focus.
---@param file_window integer
---@return JsonlFileWindowAsShown
local function file_window_as_shown(file_window)
  local file_buffer = vim.api.nvim_win_get_buf(file_window)
  local fold_options = { "foldenable", "foldlevel", "foldmethod" }
  return {
    cursor = vim.api.nvim_win_get_cursor(file_window),
    first_line_on_screen = vim.fn.getwininfo(file_window)[1].topline,
    lines = vim.api.nvim_buf_get_lines(file_buffer, 0, -1, false),
    change_count = vim.api.nvim_buf_get_changedtick(file_buffer),
    closed = fold_answer_of_each_line(file_window, vim.fn.foldclosed),
    local_values = window_option_values(file_window, "local", fold_options),
    global_values = window_option_values(file_window, "global", fold_options),
  }
end

--- Asserts that `file_window` still shows and folds by what `as_shown` holds.
---@param file_window integer
---@param as_shown JsonlFileWindowAsShown
---@param moment string when, for the failure message
local function assert_file_window_as_it_was(file_window, as_shown, moment)
  assert_deep_eq(file_window_as_shown(file_window), as_shown, moment .. " the file's window:")
end

test('the fourteen lines of {"a":{"b":1,"c":2},"d":[1,[2,3]],"e":"x"} have the fold levels 0, 1, 2, 2, 1, 1, 2, 2, 3, 3, 2, 1, 1, 0 in the preview\'s window, read there with focus in the file\'s and the editor\'s \'shiftwidth\' 8; the preview\'s window folds by indentation as its local value; 42, "hello" and {} each have level 0, no fold; nothing is raised or printed', function()
  -- The editor's unit is not the formatter's: were it 2, as this config sets
  -- it, a preview that set no unit of its own would pass.
  assert_eq(vim.go.shiftwidth, 8, "the editor's 'shiftwidth':")
  local record = '{"a":{"b":1,"c":2},"d":[1,[2,3]],"e":"x"}'
  local file_window = open_jsonl_file({ record, "42", '"hello"', "{}" }, 1)
  -- Read before the preview opens; not `indent`, so that a write of the
  -- global value as well as the local one is seen.
  local file_values = window_option_values(file_window, "global", { "foldmethod" })
  assert_deep_eq(file_values, { foldmethod = "manual" }, "the file's window, 'foldmethod' as its global value:")
  forget_errors_and_messages()
  local preview_window = open_preview()
  wait_for_preview_lines(preview_window, formatted_lines(record))
  assert_fold_levels_read_from_the_file(
    file_window,
    preview_window,
    { 0, 1, 2, 2, 1, 1, 2, 2, 3, 3, 2, 1, 1, 0 },
    "the record,"
  )
  assert_eq(vim.api.nvim_get_current_win(), file_window, "focus after the levels are read, in the file's window:")

  assert_written_as_local_values_only(preview_window, { foldmethod = "indent" }, file_values)

  for _, one_line_record in ipairs({ "42", '"hello"', "{}" }) do
    move_in_the_file("j")
    wait_for_preview_lines(preview_window, formatted_lines(one_line_record))
    assert_deep_eq(
      fold_answer_of_each_line(preview_window, vim.fn.foldlevel),
      { 0 },
      ("fold levels of %s:"):format(one_line_record)
    )
  end
  assert_nothing_raised_or_printed()
end)

test('when a record appears in a just-opened preview no line of it is in a closed fold, for an array nested 25 levels deep, whose deepest lines have fold level 20, opened from a file\'s window with \'foldlevel\' 0 and \'foldenable\' off as its global values, and for {"a":{"b":1,"c":2},"d":[1,[2,3]],"e":"x"}, opened from one with \'foldlevel\' 0 and \'foldenable\' on; the preview\'s window has \'foldlevel\' 20 and \'foldenable\' on as its local values, its global values the file\'s window\'s; nothing is raised or printed', function()
  ---@type { record: string, deepest_level: integer, editor_foldenable: boolean }[]
  local records = {
    -- Nested deeper than the 20 levels indentation folds reach
    -- (`:help 'foldnestmax'`): its deepest lines have level 20, and a fold
    -- level of 19 would close them. First, so that such a fold level is
    -- seen as closed lines before the option values are read. Folding is
    -- off in the window it is opened from, so that a preview that did not
    -- switch it on would show no fold levels (`:help 'foldenable'`), and
    -- one that switched it on with a plain write would change the global
    -- value too.
    { record = ("["):rep(25) .. "1" .. ("]"):rep(25), deepest_level = 20, editor_foldenable = false },
    -- The editor's defaults.
    { record = '{"a":{"b":1,"c":2},"d":[1,[2,3]],"e":"x"}', deepest_level = 3, editor_foldenable = true },
  }
  for _, case in ipairs(records) do
    with_editor_window_options({ foldenable = case.editor_foldenable }, function()
      -- A file of its own each time, which closes the preview before, so
      -- that the record is the first one a just-opened preview shows.
      local file_window = open_jsonl_file({ case.record }, 1)
      -- The file's window's global values: 0 closes every fold
      -- (`:help 'foldlevel'`).
      local file_values = window_option_values(file_window, "global", { "foldlevel", "foldenable" })
      assert_deep_eq(
        file_values,
        { foldlevel = 0, foldenable = case.editor_foldenable },
        "the file's window, 'foldlevel' and 'foldenable' as its global values:"
      )
      forget_errors_and_messages()
      local preview_window = open_preview()
      local lines = formatted_lines(case.record)
      wait_for_preview_lines(preview_window, lines)
      assert_eq(vim.api.nvim_get_current_win(), file_window, "focus once the record appears, in the file's window:")

      assert_every_fold_open(preview_window, case.deepest_level, case.record .. ",")

      assert_written_as_local_values_only(preview_window, { foldlevel = 20, foldenable = true }, file_values)
      assert_nothing_raised_or_printed()
    end)
  end
end)

test('with focus in the preview\'s window, za on a member closes the lines of its container\'s members into one fold, the lines that open and close the container staying visible, and za again opens it; on the opening line of a nested container it closes every line between the record\'s first and last; for {"a":{"b":1,"c":2},"e":"x"} and for the array [[1,2],[3,4]]; the preview\'s buffer maps no key beginning with z; the file\'s window is unchanged, and back in the file the preview still follows the cursor; nothing is raised or printed', function()
  -- Every container has two members: the fold of a container of one member
  -- takes up one screen row and is never shown closed
  -- (`:help 'foldminlines'`).
  ---@type { record: string, lines: string[], member_line: integer, closed_by_member: integer[], opening_line: integer, closed_by_opening: integer[] }[]
  local records = {
    {
      record = '{"a":{"b":1,"c":2},"e":"x"}',
      lines = { "{", '  "a": {', '    "b": 1,', '    "c": 2', "  },", '  "e": "x"', "}" },
      member_line = 3,
      closed_by_member = { -1, -1, 3, 3, -1, -1, -1 },
      opening_line = 2,
      closed_by_opening = { -1, 2, 2, 2, 2, 2, -1 },
    },
    {
      record = "[[1,2],[3,4]]",
      lines = { "[", "  [", "    1,", "    2", "  ],", "  [", "    3,", "    4", "  ]", "]" },
      member_line = 3,
      closed_by_member = { -1, -1, 3, 3, -1, -1, -1, -1, -1, -1 },
      opening_line = 2,
      closed_by_opening = { -1, 2, 2, 2, 2, 2, 2, 2, 2, -1 },
    },
  }

  for _, case in ipairs(records) do
    -- A file of its own each time, which closes the preview before, so that
    -- no fold closed on the first record is left over.
    local file_window, file_buffer, preview_window = open_file_with_preview_shown({ case.record, '{"id":2}' }, 1)
    -- Literal lines, so that the line numbers typed below are the lines meant.
    wait_for_preview_lines(preview_window, case.lines)
    assert_no_line_in_a_closed_fold(preview_window, case.record .. ", before za,")
    local file_window_before = file_window_as_shown(file_window)
    forget_errors_and_messages()
    enter_the_preview(preview_window)

    -- Read with the preview's buffer current, since `maplist()` sees the
    -- mappings local to the current buffer only. Every fold command begins
    -- with z (`:help fold-commands`).
    ---@type string[]
    local local_mappings = {}
    ---@type string[]
    local local_mappings_beginning_with_z = {}
    for _, mapping in ipairs(vim.fn.maplist() --[[@as JsonlMapping[] ]]) do
      if mapping.buffer == 1 then
        local mode_and_keys = mapping.mode .. " " .. mapping.lhsraw
        local_mappings[#local_mappings + 1] = mode_and_keys
        if vim.startswith(mapping.lhsraw, "z") then
          local_mappings_beginning_with_z[#local_mappings_beginning_with_z + 1] = mode_and_keys
        end
      end
    end
    -- `q` shows that these are the preview's own mappings: an empty list
    -- would pass the next check for the wrong reason.
    _H.assert_true(
      vim.tbl_contains(local_mappings, "n q"),
      ("%s, q among the mappings local to the preview's buffer: %s"):format(case.record, vim.inspect(local_mappings))
    )
    assert_deep_eq(
      local_mappings_beginning_with_z,
      {},
      ("%s, mappings local to the preview's buffer beginning with z:"):format(case.record)
    )
    _H.assert_true(
      next(vim.fn.maparg("za", "n", false, true)) == nil,
      ("%s, za is not mapped in the preview's buffer"):format(case.record)
    )

    -- On an open fold za closes one level, and on a closed one it opens it
    -- (`:help za`).
    type_keys(case.member_line .. "Gza")
    assert_closed_folds(
      preview_window,
      case.closed_by_member,
      ("%s, after za on line %d,"):format(case.record, case.member_line)
    )
    assert_file_window_as_it_was(
      file_window,
      file_window_before,
      ("%s, after za on line %d,"):format(case.record, case.member_line)
    )
    type_keys("za")
    assert_no_line_in_a_closed_fold(preview_window, case.record .. ", after za again,")
    type_keys(case.opening_line .. "Gza")
    assert_closed_folds(
      preview_window,
      case.closed_by_opening,
      ("%s, after za on line %d,"):format(case.record, case.opening_line)
    )
    assert_file_window_as_it_was(
      file_window,
      file_window_before,
      ("%s, after za on line %d,"):format(case.record, case.opening_line)
    )

    -- Back in the file with the fold left closed.
    type_keys("<C-w>h")
    assert_focus_in_the_file(file_window, file_buffer, { 1, 0 }, case.record .. ", after <C-w>h,")
    assert_file_window_as_it_was(file_window, file_window_before, case.record .. ", after <C-w>h,")
    move_in_the_file("j")
    wait_for_preview_lines(preview_window, formatted_lines('{"id":2}'))
    assert_preview_beside_the_file(file_window, preview_window, case.record .. ", after the move,")
    assert_nothing_raised_or_printed()
  end
end)

test('with focus in the preview\'s window, zM on {"a":{"b":1,"c":2},"d":[1,[2,3]],"e":"x"} closes every line of a fold level above 0 into the one fold of its first level, its first and last line staying out of it, and zR then leaves no line in a closed fold; zM then zo on that fold opens the first level and leaves the containers inside it closed, and zR opens them; the file\'s window is unchanged; nothing is raised or printed', function()
  -- Every container inside the first level has two members: the fold of a
  -- container of one member takes up one screen row and is never shown
  -- closed (`:help 'foldminlines'`). `[2,3]` is a container inside one.
  local record = '{"a":{"b":1,"c":2},"d":[1,[2,3]],"e":"x"}'
  -- Literal lines, so that the line numbers typed below are the lines meant.
  ---@type string[]
  local lines = {
    "{",
    '  "a": {',
    '    "b": 1,',
    '    "c": 2',
    "  },",
    '  "d": [',
    "    1,",
    "    [",
    "      2,",
    "      3",
    "    ]",
    "  ],",
    '  "e": "x"',
    "}",
  }
  local file_window, file_buffer, preview_window = open_file_with_preview_shown({ record, '{"id":2}' }, 1)
  wait_for_preview_lines(preview_window, lines)
  assert_deep_eq(
    fold_answer_of_each_line(preview_window, vim.fn.foldlevel),
    { 0, 1, 2, 2, 1, 1, 2, 2, 3, 3, 2, 1, 1, 0 },
    record .. ", fold levels of its lines:"
  )
  assert_no_line_in_a_closed_fold(preview_window, record .. ", before zM,")
  -- Local values neither key would leave: zM sets 'foldlevel' 0 and
  -- 'foldenable' on, zR sets 'foldlevel' to the highest fold level, 0 in a
  -- window with no fold (`:help zM`, `:help zR`). With the defaults, 0 and
  -- on, a key acting on the file's window would not show. Local values only:
  -- they leave with the file's buffer, and the next file's buffer takes the
  -- window's global ones (`:help local-options`).
  vim.wo[file_window][0].foldlevel = 3
  vim.wo[file_window][0].foldenable = false
  local file_window_before = file_window_as_shown(file_window)
  forget_errors_and_messages()
  enter_the_preview(preview_window)

  -- zM and zR are typed with the cursor on the first line, in no fold; zo
  -- would find no fold there and report it (`:help E490`).
  ---@type integer[]
  local outline = { -1, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, -1 }
  type_keys("zM")
  assert_closed_folds(preview_window, outline, record .. ", after zM,")
  assert_file_window_as_it_was(file_window, file_window_before, record .. ", after zM,")
  type_keys("zR")
  assert_no_line_in_a_closed_fold(preview_window, record .. ", after zM and zR,")
  assert_file_window_as_it_was(file_window, file_window_before, record .. ", after zR,")

  -- Line 2 is the first line of the closed fold (`:help zo`).
  type_keys("zM")
  assert_closed_folds(preview_window, outline, record .. ", after zM again,")
  type_keys("2Gzo")
  assert_closed_folds(
    preview_window,
    { -1, -1, 3, 3, -1, -1, 7, 7, 7, 7, 7, -1, -1, -1 },
    record .. ", after zM and zo on line 2,"
  )
  type_keys("zR")
  assert_no_line_in_a_closed_fold(preview_window, record .. ", after zM, zo and zR,")
  assert_file_window_as_it_was(file_window, file_window_before, record .. ", after zM, zo and zR,")

  type_keys("<C-w>h")
  assert_focus_in_the_file(file_window, file_buffer, { 1, 0 }, record .. ", after <C-w>h,")
  assert_file_window_as_it_was(file_window, file_window_before, record .. ", after <C-w>h,")
  assert_nothing_raised_or_printed()
end)

--- Types `keys` in the preview's window and comes back to the file's. The
--- redraw is typed in the preview: Neovim scrolls within a line taller than
--- the window to the cursor only when it draws the window as the current
--- one (observed), and script mode draws nothing between keys unless told
--- to (`:help :redraw`). The preview then keeps its skipped columns (`:help
--- winsaveview()`) back in the file.
---@param keys string
local function type_in_the_preview_redrawing_it_there(keys)
  type_keys("<C-w>l" .. keys .. "<Cmd>redraw<CR><C-w>h")
end

---@class JsonlRecordCutLineOnScreen
---@field record string
---@field lines string[] the preview's lines for the record, its cut line the second
---@field at_the_top string[] every coloured run with the preview at its first line
---@field scrolled string[] every coloured run with the preview scrolled to the end of its cut line, whose marker then ends on the window's last row, so that no line below it is on screen

--- Opens a file of `cut_records` with the preview on the first and asserts,
--- for each in turn, reached by `j` in the file, that the preview shows its
--- lines and, after a redraw, exactly its coloured runs at the top of the
--- preview and again scrolled to the end of its cut line, where every byte
--- from the line's last quote to its last `…` is on screen. The runs leave
--- out those drawn in NonText over a line taller than the window. Each run
--- of `filler` is written as three, since how many show depends on the
--- screen's size.
---@param cut_records JsonlRecordCutLineOnScreen[]
---@param filler string the one character the cut keys and strings are made of, which no other text of the records' lines or markers holds, so that only its runs are written as three
local function assert_cut_lines_coloured(cut_records, filler)
  ---@param preview_window integer
  ---@return string[]
  local function coloured_runs(preview_window)
    ---@type string[]
    local runs = {}
    for _, run in ipairs(_J.coloured_text_on_screen(preview_window, PREVIEW_HIGHLIGHT_GROUPS_AND_NON_TEXT)) do
      if not vim.endswith(run, " in NonText") then
        -- A Vim pattern, not a Lua one: Lua's `+` repeats a single byte, the
        -- last of a character of several.
        runs[#runs + 1] = vim.fn.substitute(run, "\\V" .. filler .. "\\+", filler:rep(3), "g")
      end
    end
    return runs
  end

  ---@type string[]
  local records = {}
  for record_number, cut_record in ipairs(cut_records) do
    records[record_number] = cut_record.record
  end
  open_jsonl_file(records, 1)
  forget_errors_and_messages()
  local preview_window = open_preview()

  for record_number, cut_record in ipairs(cut_records) do
    if record_number > 1 then
      move_in_the_file("j")
    end
    wait_for_preview_lines(preview_window, cut_record.lines)

    vim.cmd.redraw()

    assert_deep_eq(
      coloured_runs(preview_window),
      cut_record.at_the_top,
      ("record %d, at the top of the preview, coloured text:"):format(record_number)
    )

    type_in_the_preview_redrawing_it_there("2G$")
    -- From the last closing quote to the last `…`: the colon, the comma and
    -- the spaces among them, absent from the runs, are on screen and so
    -- drawn in no colour.
    local cut_line = cut_record.lines[2]
    local last_quote = cut_line:find('"[^"]*$')
    _H.assert_true(last_quote ~= nil, ("record %d, its cut line holds a quote:"):format(record_number))
    ---@cast last_quote -nil
    local last_marker = cut_line:find("… %d+ more characters$")
    _H.assert_true(last_marker ~= nil, ("record %d, its cut line ends in a marker:"):format(record_number))
    ---@cast last_marker -nil
    assert_bytes_on_screen(
      preview_window,
      2,
      last_quote,
      last_marker,
      ("record %d, scrolled to the end of its cut line"):format(record_number)
    )

    vim.cmd.redraw()

    assert_deep_eq(
      coloured_runs(preview_window),
      cut_record.scrolled,
      ("record %d, scrolled to the end of its cut line, coloured text:"):format(record_number)
    )
  end
  assert_redraws_raised_nothing_or_printed()
end

test("a string cut short and its marker are two colours on one line: on a member whose string value is 5 characters longer than the formatter's default limit, followed by another member or the last of its object, the key is drawn with JsonlRecordKey, the string from its opening quote, seen at the top of the preview, to its closing quote, seen with the preview scrolled to the end of the line, with JsonlRecordString, the marker from its … to the end of the line as one run with JsonlRecordTrimmed, and the comma and the two spaces between them, on screen, with neither; nothing is raised or printed", function()
  local shown_characters = json_formatter.DEFAULT_LIMITS.string_characters
  local cut = ("z"):rep(shown_characters + 5)
  local shown = ("z"):rep(shown_characters)
  local at_the_top = { 'line 2: "text" in JsonlRecordKey', 'line 2: "zzz in JsonlRecordString' }
  local scrolled = { 'line 2: zzz" in JsonlRecordString', "line 2: … 5 more characters in JsonlRecordTrimmed" }
  assert_cut_lines_coloured({
    {
      record = '{"text":"' .. cut .. '","n":1}',
      lines = { "{", '  "text": "' .. shown .. '",  … 5 more characters', '  "n": 1', "}" },
      at_the_top = at_the_top,
      scrolled = scrolled,
    },
    {
      record = '{"text":"' .. cut .. '"}',
      lines = { "{", '  "text": "' .. shown .. '"  … 5 more characters', "}" },
      at_the_top = at_the_top,
      scrolled = scrolled,
    },
  }, "z")
end)

test("opened from a JSONL file shown in diff mode beside another, from a window whose global 'foldmethod' is expr, the preview leaves the folds of both diff windows as the reader left them: the fold opened by hand with zo stays open in both and the other stays closed; nothing is raised or printed", function()
  -- Sixty records, the thirtieth different in the second file: the diff
  -- folds the lines more than six away from it (`:help fold-diff`, the
  -- context of 'diffopt'), lines 1 to 23 and 37 to 60.
  local records = records_of_ids(60)
  ---@type string[]
  local other_records = vim.list_extend({}, records)
  other_records[30] = '{"id":300}'
  local file_window = open_jsonl_file(records, 5)
  -- A global fold expression that asks nothing.
  with_editor_window_options({ foldmethod = "expr", foldexpr = "0" }, function()
    local ran, error_raised = pcall(function()
      vim.cmd("diffthis")
      local other_window = open_a_second_jsonl_file_to_the_right(other_records, 1)
      vim.cmd("diffthis")
      vim.api.nvim_set_current_win(file_window)
      ---@type integer[]
      local closed_after_zo = {}
      for line = 1, 60 do
        closed_after_zo[line] = line < 37 and -1 or 37
      end
      ---@type integer[]
      local closed_before_zo = vim.list_extend({}, closed_after_zo)
      for line = 1, 23 do
        closed_before_zo[line] = 1
      end
      assert_closed_folds(file_window, closed_before_zo, "the file's window, before zo,")
      assert_closed_folds(other_window, closed_before_zo, "the other diff window, before zo,")
      type_keys("zo")
      -- Scroll-bound diff windows keep the same folds open (`:help fold-diff`).
      assert_closed_folds(file_window, closed_after_zo, "the file's window, after zo,")
      assert_closed_folds(other_window, closed_after_zo, "the other diff window, after zo,")
      forget_errors_and_messages()
      local preview_window = open_preview()
      wait_for_preview_lines(preview_window, formatted_lines(records[5]))
      _J.run_scheduled_callbacks()
      vim.cmd("redraw")
      assert_closed_folds(file_window, closed_after_zo, "the file's window, after <leader>jr,")
      assert_closed_folds(other_window, closed_after_zo, "the other diff window, after <leader>jr,")
      assert_nothing_raised_or_printed()
    end)
    vim.cmd("diffoff!")
    if not ran then
      error(error_raised, 0)
    end
  end)
end)

test('on the records `{"a": 1,`, `{"a":1} trailing`, `{"a":1}{"b":2}`, an array the formatter would trim followed by ` x`, and `{"id":1`, none of them valid JSON, no character of the decoder\'s message the preview shows is drawn in a colour after a redraw, none with any of the five highlight groups, also right after a valid record, and the valid record of the same file before them is drawn in its colours, also once moved back to; nothing is raised or printed', function()
  local records = {
    '{"id":1,"tags":["a"],"ok":true}',
    '{"a": 1,',
    '{"a":1} trailing',
    '{"a":1}{"b":2}',
    record_trimmed_in_one_place() .. " x",
    '{"id":1',
  }
  ---@type table<integer, string> the decoder's message, by record number
  local messages = {}
  for record_number = 2, #records do
    local message = decoder_message(records[record_number])
    _H.assert_false(vim.tbl_contains(vim.tbl_values(messages), message), ("the decoder gives record %d a message of its own:"):format(record_number))
    messages[record_number] = message
  end

  --- Asserts, under `moment`, that the preview shows record 1 and, in the
  --- first redraw that draws it, draws its keys, number, string and literal
  --- in their colours.
  ---@param preview_window integer
  ---@param moment string
  local function assert_valid_record_coloured(preview_window, moment)
    assert_deep_eq(coloured_in_the_first_redraw_of(preview_window, { "{", '  "id": 1,', '  "tags": [', '    "a"', "  ],", '  "ok": true', "}" }), {
      'line 2: "id" in JsonlRecordKey',
      "line 2: 1 in JsonlRecordNumber",
      'line 3: "tags" in JsonlRecordKey',
      'line 4: "a" in JsonlRecordString',
      'line 6: "ok" in JsonlRecordKey',
      "line 6: true in JsonlRecordLiteral",
    }, moment .. ", coloured text of record 1:")
  end

  open_jsonl_file(records, 1)
  forget_errors_and_messages()
  local preview_window = open_preview()
  assert_valid_record_coloured(preview_window, "opened on it")

  for record_number = 2, #records do
    move_in_the_file("j")
    assert_lines_shown_uncoloured(
      preview_window,
      { messages[record_number] },
      ("record %d, the decoder's message"):format(record_number)
    )
  end
  move_in_the_file("gg")

  assert_valid_record_coloured(preview_window, "moved back to it")
  assert_redraws_raised_nothing_or_printed()
end)

test("a cut key keeps the key colour beside its marker: on a member whose key is 3 characters longer than the formatter's default limit and whose value is 12, followed by another member, the key is drawn with JsonlRecordKey from its opening quote, seen at the top of the preview, to its closing quote, seen with the preview scrolled to the end of the line, 12 with JsonlRecordNumber and the marker from its … to the end of the line as one run with JsonlRecordTrimmed, and the colon, the space after it, the comma and the spaces before the marker, on screen, with none of them; on a member whose key and string value are both cut, the key's marker and the value's after it are each one run with JsonlRecordTrimmed, and the two spaces between them, on screen, are not coloured; nothing is raised or printed", function()
  local shown_characters = json_formatter.DEFAULT_LIMITS.string_characters
  local cut_key = ("z"):rep(shown_characters + 3)
  local cut_value = ("z"):rep(shown_characters + 5)
  local shown = ("z"):rep(shown_characters)
  local at_the_top = { 'line 2: "zzz in JsonlRecordKey' }
  -- The key's marker comes after the value, and after the value's marker
  -- when both are cut; the two counts differ so that each run names its own.
  assert_cut_lines_coloured({
    {
      record = '{"' .. cut_key .. '":12,"n":1}',
      lines = { "{", '  "' .. shown .. '": 12,  … 3 more characters', '  "n": 1', "}" },
      at_the_top = at_the_top,
      scrolled = {
        'line 2: zzz" in JsonlRecordKey',
        "line 2: 12 in JsonlRecordNumber",
        "line 2: … 3 more characters in JsonlRecordTrimmed",
      },
    },
    {
      record = '{"' .. cut_key .. '":"' .. cut_value .. '","n":1}',
      lines = {
        "{",
        '  "' .. shown .. '": "' .. shown .. '",  … 3 more characters  … 5 more characters',
        '  "n": 1',
        "}",
      },
      at_the_top = at_the_top,
      scrolled = {
        'line 2: zzz" in JsonlRecordString',
        "line 2: … 3 more characters in JsonlRecordTrimmed",
        "line 2: … 5 more characters in JsonlRecordTrimmed",
      },
    },
  }, "z")
end)

test('every line of a record holding keys, strings, numbers, literals, nested and empty containers and an array 5 items longer than the formatter\'s default limit is drawn as the formatter\'s spans for it say, seen at the top of the preview and scrolled to its end: each character inside a span with the group of its kind, outside every span with none of the five; the lines of only brackets, `{`, `}`, `[`, `],` and `},`, in none, on `  "a": {`, `  "d": [`, `  "e": [],` and `  "o": {}` only the key, and the colon and the space after a key, the comma ending a line and the indentation in none; nothing is raised or printed', function()
  local shown_items = json_formatter.DEFAULT_LIMITS.array_items
  -- The array of `"d"`: a nested array, then the numbers 2 to 25, 25 items.
  ---@type string[]
  local numbers = {}
  for number = 2, shown_items + 5 do
    numbers[#numbers + 1] = tostring(number)
  end
  local record = '{"a":{"b":-1.5,"c":"x"},"d":[[true,null],' .. table.concat(numbers, ",") .. '],"e":[],"o":{}}'
  ---@type string[]
  local lines = { "{", '  "a": {', '    "b": -1.5,', '    "c": "x"', "  },", '  "d": [', "    [", "      true,", "      null", "    ]," }
  for number = 2, shown_items do
    lines[#lines + 1] = ("    %d,"):format(number)
  end
  vim.list_extend(lines, { "    … 5 more items", "  ],", '  "e": [],', '  "o": {}', "}" })
  -- The coloured runs of the lines the criteria name, written out, so that
  -- they hold whatever the formatter's spans say.
  ---@type table<integer, string[]>
  local runs_of_line = {
    [1] = {},
    [2] = { '"a" in JsonlRecordKey' },
    [3] = { '"b" in JsonlRecordKey', "-1.5 in JsonlRecordNumber" },
    [5] = {},
    [6] = { '"d" in JsonlRecordKey' },
    [7] = {},
    [8] = { "true in JsonlRecordLiteral" },
    [10] = {},
    [31] = {},
    [32] = { '"e" in JsonlRecordKey' },
    [33] = { '"o" in JsonlRecordKey' },
    [34] = {},
  }
  open_jsonl_file({ record }, 1)
  forget_errors_and_messages()
  local preview_window = open_preview()
  wait_for_preview_lines(preview_window, lines)
  ---@type table<string, true>
  local kinds = {}
  for _, line in ipairs(lines) do
    for _, span in ipairs(json_formatter.spans(line)) do
      kinds[span.kind] = true
    end
  end
  local kinds_in_the_record = vim.tbl_keys(kinds)
  table.sort(kinds_in_the_record)
  assert_deep_eq(kinds_in_the_record, { "key", "literal", "number", "string", "trimmed" }, "kinds of the record's spans:")

  --- Redraws, asserts that every line on screen is on it whole and drawn
  --- exactly as the formatter's spans for it say, and the lines of
  --- `runs_of_line` on screen as written out; returns the first and last
  --- line on screen.
  ---@param view string where the preview is scrolled, for the failure message
  ---@return integer first_line
  ---@return integer last_line
  local function assert_lines_on_screen_drawn_as_their_spans(view)
    vim.cmd.redraw()

    local coloured = _J.coloured_text_on_screen(preview_window, PREVIEW_HIGHLIGHT_GROUPS)
    -- Read after the redraw: before it, `w0` may be stale (`:help getpos()`).
    local first_line, last_line = vim.fn.line("w0", preview_window), vim.fn.line("w$", preview_window)
    ---@type string[]
    local expected = {}
    for line_number = first_line, last_line do
      local line = lines[line_number]
      assert_bytes_on_screen(preview_window, line_number, 1, #line, ("%s, line %d"):format(view, line_number))
      for _, span in ipairs(json_formatter.spans(line)) do
        expected[#expected + 1] = ("line %d: %s in %s"):format(
          line_number,
          line:sub(span.start_column + 1, span.end_column),
          PREVIEW_HIGHLIGHT_GROUP_OF_KIND[span.kind]
        )
      end
      local written_out = runs_of_line[line_number]
      if written_out then
        local prefix = ("line %d: "):format(line_number)
        ---@type string[]
        local runs = {}
        for _, run in ipairs(coloured) do
          if vim.startswith(run, prefix) then
            runs[#runs + 1] = run:sub(#prefix + 1)
          end
        end
        assert_deep_eq(runs, written_out, ("%s, coloured text of line %d:"):format(view, line_number))
      end
    end
    assert_deep_eq(coloured, expected, view .. ", coloured text against the formatter's spans:")
    return first_line, last_line
  end

  local top_first, top_last = assert_lines_on_screen_drawn_as_their_spans("at the top of the preview")
  scroll_the_preview_to_its_end(preview_window, #lines, "the record")
  local end_first, end_last = assert_lines_on_screen_drawn_as_their_spans("scrolled to its end")
  -- Every line was on screen in one of the two views.
  assert_deep_eq(
    { top_first, end_last, end_first <= top_last + 1 },
    { 1, #lines, true },
    "first line at the top, last line scrolled to the end, and no line between unseen:"
  )
  assert_redraws_raised_nothing_or_printed()
end)

test("the record preview's HIGHLIGHT_OF_TOKEN_KIND gives each token kind a highlight group and the standard group it links to, and nothing else: each token kind has the group the preview colours it with, no other kind has an entry, and each group exists, is a link to the group its entry names and resolves to that group's colour", function()
  local highlight_of_token_kind = record_preview_highlight_of_token_kind()
  ---@type table<JsonTokenKind, string>
  local group_of_kind = {}
  for kind, highlight in pairs(highlight_of_token_kind) do
    local fields = vim.tbl_keys(highlight)
    table.sort(fields)
    assert_deep_eq(fields, { "group", "link" }, ("the entry of %s holds:"):format(kind))
    -- `assert_group_links_to` reads the colour this spec gives the link.
    _H.assert_true(
      COLOUR_OF_LINK_TARGET[highlight.link] ~= nil,
      ("the entry of %s links to %s, one of the groups this spec gives a colour:"):format(kind, highlight.link)
    )
    assert_group_links_to(highlight.group, highlight.link)
    group_of_kind[kind] = highlight.group
  end
  assert_deep_eq(group_of_kind, PREVIEW_HIGHLIGHT_GROUP_OF_KIND, "the group of each token kind in the table:")
end)

test("every token kind the formatter lists has an entry in the record preview's HIGHLIGHT_OF_TOKEN_KIND, and the table has an entry for no name the formatter does not list", function()
  local highlight_of_token_kind = record_preview_highlight_of_token_kind()
  ---@type JsonTokenKind[]
  local kinds_without_an_entry = {}
  for _, kind in ipairs(json_formatter.TOKEN_KINDS) do
    if highlight_of_token_kind[kind] == nil then
      kinds_without_an_entry[#kinds_without_an_entry + 1] = kind
    end
  end
  ---@type string[]
  local names_not_listed = {}
  for name in pairs(highlight_of_token_kind) do
    if not vim.list_contains(json_formatter.TOKEN_KINDS, name) then
      names_not_listed[#names_not_listed + 1] = name
    end
  end
  -- `pairs` visits the table in no set order (`:help next()`).
  table.sort(names_not_listed)
  assert_deep_eq(kinds_without_an_entry, {}, "the formatter's token kinds with no entry in the table, so no highlight group:")
  assert_deep_eq(names_not_listed, {}, "the names in the table that the formatter does not list as a token kind:")
end)

test('after @property is given another colour, JsonlRecordKey resolves to it at once, and so does each of the other highlight groups of the preview after the standard group it links to is: each is still that link, and no highlight group is defined but the one recoloured; with the preview showing {"name":"second","id":2}, the next redraw draws "name" and "id" in the new colour and the rest as before, and the record is not formatted again: no worker request, its lines, change count and title as they were; nothing is raised or printed', function()
  open_jsonl_file({ '{"id":1}', '{"name":"second","id":2}', '{"id":3}' }, 2)
  forget_errors_and_messages()
  local preview_window = open_preview()
  wait_for_preview_lines(preview_window, { "{", '  "name": "second",', '  "id": 2', "}" })
  -- Drawn once in the spec's colour, so the redraw after the recolour is the
  -- next one.
  vim.cmd.redraw()
  local as_shown = preview_as_shown(preview_window)
  local new_colour = "#ff00ff"

  ---@type string[]
  local groups_defined = {}
  local real_set_hl = vim.api.nvim_set_hl
  ---@param ns_id integer
  ---@param name string
  ---@param val vim.api.keyset.highlight
  ---@diagnostic disable-next-line: duplicate-set-field
  vim.api.nvim_set_hl = function(ns_id, name, val)
    groups_defined[#groups_defined + 1] = name
    real_set_hl(ns_id, name, val)
  end
  -- The stub and the spec's colours are put back also when an assertion
  -- fails, so the later cases find the colours they compare against.
  local ran, error_raised = pcall(function()
    ---@type string[]
    local coloured = {}
    local requests = _J.count_worker_requests_during(function()
      vim.api.nvim_set_hl(0, "@property", { fg = new_colour })
      vim.cmd.redraw()
      -- JsonlRecordKey is not passed, so a key's cells read as their colour.
      coloured = _J.coloured_text_on_screen(preview_window, { "JsonlRecordString", "JsonlRecordNumber" })
    end)
    assert_deep_eq(coloured, {
      'line 2: "name" in ' .. new_colour,
      'line 2: "second" in JsonlRecordString',
      'line 3: "id" in ' .. new_colour,
      "line 3: 2 in JsonlRecordNumber",
    }, "coloured text of the preview after the recolour and a redraw:")
    assert_eq(requests.started, 0, "worker requests started by the recolour and the redraw:")
    assert_preview_as_it_was(preview_window, as_shown, "after the recolour and a redraw,")
    assert_deep_eq(groups_defined, { "@property" }, "highlight groups defined by the recolour and the redraw:")
    vim.api.nvim_set_hl(0, "@property", { fg = COLOUR_OF_LINK_TARGET["@property"] })

    for _, highlight in pairs(record_preview_highlight_of_token_kind()) do
      groups_defined = {}
      vim.api.nvim_set_hl(0, highlight.link, { fg = new_colour })
      assert_group_links_to(highlight.group, highlight.link, new_colour)
      assert_deep_eq(groups_defined, { highlight.link }, ("highlight groups defined by recolouring %s:"):format(highlight.link))
      vim.api.nvim_set_hl(0, highlight.link, { fg = COLOUR_OF_LINK_TARGET[highlight.link] })
    end
  end)
  vim.api.nvim_set_hl = real_set_hl
  give_link_targets_the_spec_colours()
  if not ran then
    error(error_raised, 0)
  end
  assert_redraws_raised_nothing_or_printed()
end)

-- A colourscheme of five colours that differ from each other, from the
-- spec's and from `Normal`'s.
---@type table<string, string>
local COLOUR_OF_LINK_TARGET_IN_ANOTHER_COLOURSCHEME = {
  ["@property"] = "#ff5f5f",
  ["@string"] = "#5fff5f",
  ["@number"] = "#5f5fff",
  ["@boolean"] = "#ffff5f",
  DiagnosticInfo = "#5fffff",
}

--- Does by hand what `:colorscheme` does (`:help :colorscheme`): clears
--- every highlight group (`:help :hi-clear`), asserting that the
--- preview's are left empty, so that none passes as a link that survived,
--- gives the standard groups the colourscheme's colours, then sends
--- `ColorScheme`.
---@param colour_of_link_target table<string, string>
---@param moment string when, for the failure message
local function change_colourscheme(colour_of_link_target, moment)
  vim.cmd("highlight clear")
  for _, highlight in pairs(record_preview_highlight_of_token_kind()) do
    assert_deep_eq(
      vim.api.nvim_get_hl(0, { name = highlight.group, create = false }),
      {},
      ("%s %s after :highlight clear:"):format(moment, highlight.group)
    )
  end
  for group, colour in pairs(colour_of_link_target) do
    vim.api.nvim_set_hl(0, group, { fg = colour })
  end
  vim.api.nvim_exec_autocmds("ColorScheme", {})
end

--- Runs `action`, then gives the groups the preview's highlight groups
--- link to the spec's colours again, also when `action` raises, so that the
--- later cases find the colours they compare against.
---@param action fun()
local function with_the_spec_colours_put_back_afterwards(action)
  local ran, error_raised = pcall(action)
  give_link_targets_the_spec_colours()
  if not ran then
    error(error_raised, 0)
  end
end

test('after what :colorscheme does, every highlight group cleared, the colourscheme\'s groups defined and ColorScheme sent, each highlight group of the preview is again a link to its standard group and resolves to the colour the new colourscheme gives it; with the preview open across the change and scrolled to the end of a record holding keys, strings, numbers, a literal and a trimmed array, the next redraw draws them and the trim marker in the new colours, no cursor moved and the record not formatted again; changing back defines them again; nothing is raised or printed', function()
  local shown_items = json_formatter.DEFAULT_LIMITS.array_items
  -- `{`, `"list": [`, the items shown from 1 on, then the marker line.
  local record = '{"list":' .. _J.json_array_of_numbers(shown_items + 1) .. ',"name":"second","id":2,"ok":true}'
  local file_window = open_jsonl_file({ '{"id":1}', record }, 2)
  forget_errors_and_messages()
  local preview_window = open_preview()
  local lines = formatted_lines(record)
  wait_for_preview_lines(preview_window, lines)
  -- Scrolled to its end, the preview shows every kind at once: the last
  -- items, the marker line and the three members below the array.
  scroll_the_preview_to_its_end(preview_window, #lines, "before the change,")
  vim.cmd.redraw()
  local first_line_on_screen = vim.fn.line("w0", preview_window)
  local as_shown = preview_as_shown(preview_window)
  local cursors = { vim.api.nvim_win_get_cursor(file_window), vim.api.nvim_win_get_cursor(preview_window) }

  -- Every run on screen, named after the standard group whose colour it is
  -- drawn in: whatever colourscheme gives those colours, the runs are these.
  ---@type string[]
  local expected = {}
  for line = first_line_on_screen, shown_items + 2 do
    expected[#expected + 1] = ("line %d: %d in @number"):format(line, line - 2)
  end
  vim.list_extend(expected, {
    "line 23: … 1 more item in DiagnosticInfo",
    'line 25: "name" in @property',
    'line 25: "second" in @string',
    'line 26: "id" in @property',
    "line 26: 2 in @number",
    'line 27: "ok" in @property',
    "line 27: true in @boolean",
  })
  with_the_spec_colours_put_back_afterwards(function()
    for _, change in ipairs({
      { colours = COLOUR_OF_LINK_TARGET_IN_ANOTHER_COLOURSCHEME, moment = "after the change," },
      { colours = COLOUR_OF_LINK_TARGET, moment = "after the change back," },
    }) do
      ---@type string[]
      local coloured = {}
      local requests = _J.count_worker_requests_during(function()
        change_colourscheme(change.colours, change.moment)
        vim.cmd.redraw()
        coloured = _J.coloured_text_on_screen(preview_window, vim.tbl_keys(change.colours))
      end)
      assert_deep_eq(coloured, expected, change.moment .. " coloured text of the preview after a redraw:")
      for _, highlight in pairs(record_preview_highlight_of_token_kind()) do
        assert_group_links_to(highlight.group, highlight.link, change.colours[highlight.link])
      end
      assert_deep_eq(
        { vim.api.nvim_win_get_cursor(file_window), vim.api.nvim_win_get_cursor(preview_window) },
        cursors,
        change.moment .. " cursors of the file's window and the preview's:"
      )
      assert_eq(requests.started, 0, change.moment .. " worker requests started by the change and the redraw:")
      assert_preview_as_it_was(preview_window, as_shown, change.moment)
    end
  end)
  assert_redraws_raised_nothing_or_printed()
end)

test('with no preview open, after previews were opened on two files and closed with q, <leader>jr and :close, exactly one ColorScheme autocommand exists, the record preview\'s, in an autocommand group of its own, the same one with one preview open, with two, and after each close; a colourscheme change then leaves each highlight group of the preview a link to its standard group in the colour the new colourscheme gives it, and a preview opened afterwards draws {"name":"second","id":2,"ok":true} in those colours in its first redraw; nothing is raised or printed', function()
  local records = { '{"id":1}', '{"name":"second","id":2,"ok":true}', '{"id":3}' }
  local lines = formatted_lines(records[2])
  local first_window = open_jsonl_file(records, 2)
  local second_window = open_a_second_jsonl_file_to_the_right(records, 2)
  vim.api.nvim_set_current_win(first_window)
  forget_errors_and_messages()

  --- Every `ColorScheme` autocommand, as `:autocmd ColorScheme` lists it:
  --- its id, its autocommand group and its description
  --- (`:help nvim_get_autocmds()`). The id tells the same autocommand from
  --- one that replaced it.
  ---@return string[]
  local function colour_scheme_autocommands()
    ---@type string[]
    local described = {}
    for _, autocommand in ipairs(vim.api.nvim_get_autocmds({ event = "ColorScheme" })) do
      described[#described + 1] = ("id %s in %s: %s"):format(
        tostring(autocommand.id),
        autocommand.group_name or "no group",
        autocommand.desc or "no description"
      )
    end
    return described
  end

  local first_preview = open_preview()
  wait_for_preview_lines(first_preview, lines)
  local at_first = colour_scheme_autocommands()
  assert_eq(#at_first, 1, "with one preview open, ColorScheme autocommands:")
  -- Its group and description, not only the count: with one preview open,
  -- an autocommand made per preview would also be one.
  assert_eq(
    at_first[1]:gsub("^id %d+ ", "", 1),
    "in jsonl-record-preview-highlight-groups: Record preview: define its highlight groups again",
    "with one preview open, the ColorScheme autocommand without its id:"
  )

  vim.api.nvim_set_current_win(second_window)
  local second_preview = open_preview()
  wait_for_preview_lines(second_preview, lines)
  assert_deep_eq(colour_scheme_autocommands(), at_first, "with two previews open, ColorScheme autocommands:")

  close_the_preview(second_preview, "q in the preview", "after q in the second file's preview,")
  _J.run_scheduled_callbacks()
  assert_deep_eq(colour_scheme_autocommands(), at_first, "after q in the second file's preview, ColorScheme autocommands:")

  vim.api.nvim_set_current_win(first_window)
  close_the_preview(first_preview, "<leader>jr in the file", "after <leader>jr in the first file,")
  _J.run_scheduled_callbacks()
  assert_deep_eq(colour_scheme_autocommands(), at_first, "after <leader>jr in the first file, ColorScheme autocommands:")

  local reopened_preview = open_preview()
  wait_for_preview_lines(reopened_preview, lines)
  close_the_preview(reopened_preview, ":close in the preview", "after :close in the reopened preview,")
  -- A close by hand forgets the preview in a deferred callback: run it, so
  -- that the preview's own autocommand group is gone before the count.
  _J.run_scheduled_callbacks()
  assert_deep_eq(colour_scheme_autocommands(), at_first, "after :close in the reopened preview, ColorScheme autocommands:")
  assert_windows_side_by_side({ first_window, second_window }, "with every preview closed,")

  with_the_spec_colours_put_back_afterwards(function()
    local new_colours = COLOUR_OF_LINK_TARGET_IN_ANOTHER_COLOURSCHEME
    change_colourscheme(new_colours, "with no preview open,")
    -- Read before any preview opens, so that groups defined only when one
    -- opens do not pass.
    for _, highlight in pairs(record_preview_highlight_of_token_kind()) do
      assert_group_links_to(highlight.group, highlight.link, new_colours[highlight.link])
    end

    vim.api.nvim_set_current_win(first_window)
    local preview_window = open_preview()
    wait_for_preview_lines(preview_window, lines)
    -- Nothing redraws by itself in script mode: this `:redraw` is the first
    -- to draw the preview.
    vim.cmd.redraw()
    local coloured = _J.coloured_text_on_screen(preview_window, vim.tbl_keys(new_colours))
    assert_deep_eq(coloured, {
      'line 2: "name" in @property',
      'line 2: "second" in @string',
      'line 3: "id" in @property',
      "line 3: 2 in @number",
      'line 4: "ok" in @property',
      "line 4: true in @boolean",
    }, "coloured text of the preview opened after the change, after its first redraw:")
    assert_deep_eq(colour_scheme_autocommands(), at_first, "after the change and a preview opened again, ColorScheme autocommands:")
  end)
  assert_redraws_raised_nothing_or_printed()
end)

test('with two JSONL files side by side, each with its preview open, one redraw draws both previews in their colours, each its own record\'s; once <leader>jr closes the first file\'s preview, the next redraw still draws the second\'s in its colours, and the first file\'s preview opened again is drawn in its colours beside it; nothing is raised or printed', function()
  -- Records of different shapes, their strings, numbers and literals on
  -- other lines and at other columns, so that a preview coloured from the
  -- other one's lines, or not coloured at all, shows; their lines are
  -- narrower than a preview is with four windows side by side, so none wraps.
  local first_records = { '{"id":1}', '{"a":"x","b":1,"c":true}' }
  local second_records = { '{"id":1}', '{"d":2,"e":null,"f":"y"}' }
  ---@type string[]
  local first_coloured = {
    'line 2: "a" in JsonlRecordKey',
    'line 2: "x" in JsonlRecordString',
    'line 3: "b" in JsonlRecordKey',
    "line 3: 1 in JsonlRecordNumber",
    'line 4: "c" in JsonlRecordKey',
    "line 4: true in JsonlRecordLiteral",
  }
  ---@type string[]
  local second_coloured = {
    'line 2: "d" in JsonlRecordKey',
    "line 2: 2 in JsonlRecordNumber",
    'line 3: "e" in JsonlRecordKey',
    "line 3: null in JsonlRecordLiteral",
    'line 4: "f" in JsonlRecordKey',
    'line 4: "y" in JsonlRecordString',
  }
  local first_window = open_jsonl_file(first_records, 2)
  local second_window = open_a_second_jsonl_file_to_the_right(second_records, 2)
  forget_errors_and_messages()

  local first_preview, second_preview =
    open_a_preview_in_each(first_window, first_records[2], second_window, second_records[2])

  -- Both are read straight after the one `:redraw`, nothing printed between.
  vim.cmd.redraw()
  assert_deep_eq({
    _J.coloured_text_on_screen(first_preview, PREVIEW_HIGHLIGHT_GROUPS),
    _J.coloured_text_on_screen(second_preview, PREVIEW_HIGHLIGHT_GROUPS),
  }, { first_coloured, second_coloured }, "with both previews open, after one redraw, coloured text of each:")

  vim.api.nvim_set_current_win(first_window)
  close_the_preview(first_preview, "<leader>jr in the file", "after <leader>jr in the first file,")
  _J.run_scheduled_callbacks()
  -- The second preview is wider now ('equalalways'), so the next `:redraw`
  -- draws it again, every cell of it.
  assert_windows_side_by_side({ first_window, second_window, second_preview }, "after <leader>jr in the first file,")

  vim.cmd.redraw()
  assert_deep_eq(
    _J.coloured_text_on_screen(second_preview, PREVIEW_HIGHLIGHT_GROUPS),
    second_coloured,
    "after the first file's preview closed, at the next redraw, coloured text of the second's:"
  )

  local reopened_preview = open_preview()
  wait_for_preview_lines(reopened_preview, formatted_lines(first_records[2]))
  assert_windows_side_by_side(
    { first_window, reopened_preview, second_window, second_preview },
    "with the first file's preview opened again,"
  )

  vim.cmd.redraw()
  assert_deep_eq({
    _J.coloured_text_on_screen(reopened_preview, PREVIEW_HIGHLIGHT_GROUPS),
    _J.coloured_text_on_screen(second_preview, PREVIEW_HIGHLIGHT_GROUPS),
  }, { first_coloured, second_coloured }, "with the first file's preview opened again, after one redraw, coloured text of each:")
  assert_redraws_raised_nothing_or_printed()
end)

test('a string value more than three times as wide as the preview\'s window is drawn with JsonlRecordString on every screen row it takes, from its opening quote on the first row, beside its key drawn with JsonlRecordKey, through the rows between to its closing quote on the last row, where the comma after it is not coloured; the line below is drawn as its own spans say; nothing is raised or printed', function()
  -- Words, so that the line breaks at their blanks ('linebreak') and the
  -- string starts on the key's row: a value with no blank would move to the
  -- next row whole.
  ---@type string[]
  local words = {}
  for number = 1, 40 do
    words[number] = "word" .. number
  end
  local value = '"' .. table.concat(words, " ") .. '"'
  local record = '{"text":' .. value .. ',"ok":true}'
  local key_and_colon = '  "text": '
  local lines = { "{", key_and_colon .. value .. ",", '  "ok": true', "}" }
  assert_deep_eq(formatted_lines(record), lines, "the formatter's lines for the record:")
  open_jsonl_file({ record }, 1)
  forget_errors_and_messages()

  local preview_window = open_preview()
  wait_for_preview_lines(preview_window, lines)

  -- The layout the colours are read on: the wrapped line whole on screen,
  -- its key and opening quote on its first row, its closing quote and comma
  -- on its last, and at least one row between them.
  local wrapped_line = lines[2]
  local preview_width = vim.api.nvim_win_get_width(preview_window)
  _H.assert_true(
    #value > 3 * preview_width,
    ("the string value, %d bytes, is more than three times as wide as the preview's window, %d columns:"):format(
      #value,
      preview_width
    )
  )
  assert_bytes_on_screen(preview_window, 2, 1, #wrapped_line, "the wrapped line")
  --- The screen row byte `byte` of the wrapped line is drawn on (`:help
  --- screenpos()`).
  ---@param byte integer
  ---@return integer
  local function row_of(byte)
    return vim.fn.screenpos(preview_window, 2, byte).row
  end
  local first_row = row_of(1)
  local last_row = row_of(#wrapped_line)
  assert_eq(row_of(#key_and_colon + 1), first_row, "screen row of the opening quote, the key's row:")
  assert_eq(row_of(#wrapped_line - 1), last_row, "screen row of the closing quote, the comma's row:")
  _H.assert_true(
    last_row - first_row >= 2,
    ("the wrapped line takes rows %d to %d, a row between its first and its last:"):format(first_row, last_row)
  )
  assert_eq(
    vim.api.nvim_win_text_height(preview_window, { start_row = 1, end_row = 1 }).all,
    last_row - first_row + 1,
    "screen rows the wrapped line takes, from its first row to its last:"
  )

  -- The string as one run: every character of it, on every row, is drawn
  -- with JsonlRecordString.
  assert_records_coloured(preview_window, PREVIEW_HIGHLIGHT_GROUPS, {
    {
      lines = lines,
      coloured = {
        'line 2: "text" in JsonlRecordKey',
        "line 2: " .. value .. " in JsonlRecordString",
        'line 3: "ok" in JsonlRecordKey',
        "line 3: true in JsonlRecordLiteral",
      },
    },
  })
  assert_redraws_raised_nothing_or_printed()
end)

test('multi-byte characters do not shift the colours: on {"k":"héllo wörld","n":1} the string is drawn with JsonlRecordString through its closing quote, the comma after it in no colour and 1 on the next line as a number; a key of multi-byte characters is drawn with JsonlRecordKey from its opening quote to its closing quote and the colon after it in no colour; both cells of each character two cells wide in a string are drawn with JsonlRecordString; a cut string of multi-byte characters is followed by its marker drawn with JsonlRecordTrimmed from its …; nothing is raised or printed', function()
  open_jsonl_file({ '{"k":"héllo wörld","n":1}', '{"ключ":"значение","ключ2":true}', '{"jp":"日本語","n":2}' }, 1)
  forget_errors_and_messages()
  local preview_window = open_preview()

  local wide_line = '  "jp": "日本語",'
  assert_records_coloured(preview_window, PREVIEW_HIGHLIGHT_GROUPS, {
    {
      lines = { "{", '  "k": "héllo wörld",', '  "n": 1', "}" },
      coloured = {
        'line 2: "k" in JsonlRecordKey',
        'line 2: "héllo wörld" in JsonlRecordString',
        'line 3: "n" in JsonlRecordKey',
        "line 3: 1 in JsonlRecordNumber",
      },
    },
    {
      lines = { "{", '  "ключ": "значение",', '  "ключ2": true', "}" },
      coloured = {
        'line 2: "ключ" in JsonlRecordKey',
        'line 2: "значение" in JsonlRecordString',
        'line 3: "ключ2" in JsonlRecordKey',
        "line 3: true in JsonlRecordLiteral",
      },
    },
    {
      lines = { "{", wide_line, '  "n": 2', "}" },
      coloured = {
        'line 2: "jp" in JsonlRecordKey',
        'line 2: "日本語" in JsonlRecordString',
        'line 3: "n" in JsonlRecordKey',
        "line 3: 2 in JsonlRecordNumber",
      },
    },
  })
  -- The layout the last colours were read on: the line whole on screen, and
  -- each wide character on two cells (`:help screenpos()`), both of which
  -- the colours were read from.
  assert_bytes_on_screen(preview_window, 2, 1, #wide_line, "the line of characters two cells wide")
  for _, character in ipairs({ "日", "本", "語" }) do
    local position = vim.fn.screenpos(preview_window, 2, (assert(wide_line:find(character, 1, true))))
    assert_eq(position.endcol, position.col + 1, ("last screen column of %s, the one after its first:"):format(character))
  end
  assert_redraws_raised_nothing_or_printed()

  -- Of `é`, two bytes each.
  local shown_characters = json_formatter.DEFAULT_LIMITS.string_characters
  local cut = ("é"):rep(shown_characters + 5)
  local shown = ("é"):rep(shown_characters)
  assert_cut_lines_coloured({
    {
      record = '{"text":"' .. cut .. '","n":1}',
      lines = { "{", '  "text": "' .. shown .. '",  … 5 more characters', '  "n": 1', "}" },
      at_the_top = { 'line 2: "text" in JsonlRecordKey', 'line 2: "ééé in JsonlRecordString' },
      scrolled = { 'line 2: ééé" in JsonlRecordString', "line 2: … 5 more characters in JsonlRecordTrimmed" },
    },
  }, "é")
end)

test('a record is coloured in the redraw that first draws it: on the first call of the waiting condition that finds the record\'s lines in the preview, a redraw draws {"name":"second","id":2} coloured when a just-opened preview shows it first, and {"a":[true,null],"b":"x"} coloured once the cursor moved to it; nothing is raised or printed', function()
  open_jsonl_file({ '{"id":1}', '{"name":"second","id":2}', '{"a":[true,null],"b":"x"}' }, 2)
  forget_errors_and_messages()
  local second_record_lines = { "{", '  "name": "second",', '  "id": 2', "}" }

  local preview_window = open_preview()
  -- Not shown yet, so the condition is what first finds the lines.
  assert_deep_eq(_J.preview_lines(preview_window), { "" }, "preview lines right after <leader>jr:")
  assert_deep_eq(
    coloured_in_the_first_redraw_of(preview_window, second_record_lines),
    {
      'line 2: "name" in JsonlRecordKey',
      'line 2: "second" in JsonlRecordString',
      'line 3: "id" in JsonlRecordKey',
      "line 3: 2 in JsonlRecordNumber",
    },
    "coloured text of the record the just-opened preview shows first, in its first redraw:"
  )

  move_in_the_file("j")
  assert_deep_eq(_J.preview_lines(preview_window), second_record_lines, "preview lines right after the move:")
  assert_deep_eq(
    coloured_in_the_first_redraw_of(preview_window, { "{", '  "a": [', "    true,", "    null", "  ],", '  "b": "x"', "}" }),
    {
      'line 2: "a" in JsonlRecordKey',
      "line 3: true in JsonlRecordLiteral",
      "line 4: null in JsonlRecordLiteral",
      'line 6: "b" in JsonlRecordKey',
      'line 6: "x" in JsonlRecordString',
    },
    "coloured text of the record the cursor moved to, in its first redraw:"
  )
  assert_redraws_raised_nothing_or_printed()
end)

test('colouring returns with the next valid record: in the first redraw that draws each body, made inside the waiting condition, {"name":"first","id":1} is drawn in its colours, the decoder\'s message for `{"a": 1,` moved to next, or an empty record or one of only spaces and tabs in its place, in no colour, and {"a":[true,null],"b":"x"} moved to after it in its colours; that first record edited in place with `$x` into one that is not valid JSON is drawn in no colour, and edited back with `p` in its colours again; nothing is raised or printed', function()
  local first_record = '{"name":"first","id":1}'
  local third_record = '{"a":[true,null],"b":"x"}'
  local first_record_lines = { "{", '  "name": "first",', '  "id": 1', "}" }
  ---@type string[]
  local first_record_coloured = {
    'line 2: "name" in JsonlRecordKey',
    'line 2: "first" in JsonlRecordString',
    'line 3: "id" in JsonlRecordKey',
    "line 3: 1 in JsonlRecordNumber",
  }
  -- The body each record in the middle is shown with, and its title, which
  -- tells the empty record from the one of spaces and tabs.
  ---@type { record: string, lines: string[], title: string }[]
  local middle_bodies = {
    { record = '{"a": 1,', lines = { decoder_message('{"a": 1,') }, title = "record 2 of 3 · 8 B · not valid JSON" },
    { record = "", lines = { "" }, title = "record 2 of 3 · 0 B · empty line" },
    { record = " \t \t", lines = { "" }, title = "record 2 of 3 · 4 B · empty line" },
  }

  for _, middle in ipairs(middle_bodies) do
    local moment = ("with %q in the middle"):format(middle.record)
    open_jsonl_file({ first_record, middle.record, third_record }, 1)
    forget_errors_and_messages()
    local preview_window = open_preview()
    assert_deep_eq(
      coloured_in_the_first_redraw_of(preview_window, first_record_lines),
      first_record_coloured,
      moment .. ", coloured text of record 1, in its first redraw:"
    )

    move_in_the_file("j")
    assert_lines_shown_uncoloured(preview_window, middle.lines, moment .. ", the body of record 2")
    assert_eq(title_in_winbar(preview_window), middle.title, moment .. ", title of record 2:")

    move_in_the_file("j")
    assert_deep_eq(
      coloured_in_the_first_redraw_of(preview_window, formatted_lines(third_record)),
      {
        'line 2: "a" in JsonlRecordKey',
        "line 3: true in JsonlRecordLiteral",
        "line 4: null in JsonlRecordLiteral",
        'line 6: "b" in JsonlRecordKey',
        'line 6: "x" in JsonlRecordString',
      },
      moment .. ", coloured text of record 3, in its first redraw:"
    )
    assert_redraws_raised_nothing_or_printed()
  end

  open_jsonl_file({ first_record, third_record }, 1)
  forget_errors_and_messages()
  local preview_window = open_preview()
  assert_deep_eq(
    coloured_in_the_first_redraw_of(preview_window, first_record_lines),
    first_record_coloured,
    "before the edit, coloured text of record 1, in its first redraw:"
  )

  edit_in_the_file("$x")
  assert_lines_shown_uncoloured(
    preview_window,
    { decoder_message('{"name":"first","id":1') },
    "record 1 edited into one that is not valid JSON, the decoder's message"
  )

  edit_in_the_file("p")
  assert_deep_eq(
    coloured_in_the_first_redraw_of(preview_window, first_record_lines),
    first_record_coloured,
    "record 1 edited back, coloured text, in its first redraw:"
  )
  assert_redraws_raised_nothing_or_printed()
end)

test('the record on screen stays coloured while the next one is being formatted: with {"name":"first","id":1} shown, after a move to a record of several megabytes, and to that record cut short, which is not valid JSON, the first record\'s lines stay in the preview, and a redraw of every window made right after the move and in every call of the waiting condition before the next body is written draws them in their colours; in the call that finds the next body, the same redraw draws the record of several megabytes in its colours and the decoder\'s message in no colour; nothing is raised or printed', function()
  local first_record = '{"name":"first","id":1}'
  local first_record_lines = { "{", '  "name": "first",', '  "id": 1', "}" }
  ---@type string[]
  local first_record_coloured = {
    'line 2: "name" in JsonlRecordKey',
    'line 2: "first" in JsonlRecordString',
    'line 3: "id" in JsonlRecordKey',
    "line 3: 1 in JsonlRecordNumber",
  }
  local large_record = record_of_several_megabytes()
  -- Cut short, the record is rejected by the decoder only at its end, so it
  -- keeps a worker busy as long.
  ---@type { record: string, is_json: boolean }[]
  local next_records = {
    { record = large_record, is_json = true },
    { record = large_record:sub(1, -2), is_json = false },
  }

  for _, moved_to in ipairs(next_records) do
    local moment = moved_to.is_json and "moving to the record of several megabytes" or "moving to that record cut short"
    open_jsonl_file({ first_record, moved_to.record }, 1)
    forget_errors_and_messages()
    local preview_window = open_preview()
    assert_deep_eq(
      coloured_in_the_first_redraw_of(preview_window, first_record_lines),
      first_record_coloured,
      moment .. ", coloured text of record 1, in its first redraw:"
    )
    local preview_buffer = vim.api.nvim_win_get_buf(preview_window)
    local change_count = vim.api.nvim_buf_get_changedtick(preview_buffer)

    local requests = _J.count_worker_requests_during(function()
      move_in_the_file("j")
    end)
    assert_deep_eq(_J.preview_lines(preview_window), first_record_lines, moment .. ", preview lines right after the move:")
    -- A plain `:redraw` draws only pending updates (`:help :redraw`): the
    -- preview's lines did not change, so it would leave their cells as the
    -- redraw before drew them, whatever the redraw hook would draw now.
    vim.cmd("redraw!")
    local coloured_right_after_the_move = _J.coloured_text_on_screen(preview_window, PREVIEW_HIGHLIGHT_GROUPS)

    -- The coloured text of each call of the waiting condition before the
    -- next body is written, and of the call that finds it.
    ---@type string[][]
    local coloured_before_the_body = {}
    local calls_with_the_request_running = 0
    ---@type string[]?
    local coloured_in_the_first_redraw = nil
    local last_line_on_screen = 0
    vim.wait(_J.RESULT_LIMIT_MS, function()
      local is_written = vim.api.nvim_buf_get_changedtick(preview_buffer) ~= change_count
      local returned = requests.returned
      vim.cmd("redraw!")
      local coloured = _J.coloured_text_on_screen(preview_window, PREVIEW_HIGHLIGHT_GROUPS)
      if not is_written then
        coloured_before_the_body[#coloured_before_the_body + 1] = coloured
        if returned == 0 then
          calls_with_the_request_running = calls_with_the_request_running + 1
        end
        return false
      end
      coloured_in_the_first_redraw = coloured
      last_line_on_screen = vim.fn.line("w$", preview_window)
      return true
    end, 10)

    assert_deep_eq(
      coloured_right_after_the_move,
      first_record_coloured,
      moment .. ", coloured text of record 1 right after the move:"
    )
    for call, coloured in ipairs(coloured_before_the_body) do
      assert_deep_eq(
        coloured,
        first_record_coloured,
        ("%s, coloured text of record 1 in call %d of the waiting condition:"):format(moment, call)
      )
    end
    -- The first call comes before any event is processed (`:help
    -- vim.wait()`), so a second one is what shows the preview while the
    -- worker is busy.
    _H.assert_true(
      calls_with_the_request_running >= 2,
      ("%s, calls of the waiting condition with the request running, %d, are 2 at least:"):format(
        moment,
        calls_with_the_request_running
      )
    )
    assert_eq(requests.started, 1, moment .. ", worker requests started by the move:")
    local coloured_next = assert(coloured_in_the_first_redraw, moment .. ": the next body is written")

    if moved_to.is_json then
      wait_for_many_preview_lines(preview_window, formatted_lines(moved_to.record))
      -- Line `n` holds member `n - 1`, one line each on screen; with too few
      -- lines on screen the list would be empty whatever is drawn.
      _H.assert_true(last_line_on_screen > 2, ("%s, last line on screen, %d, is past 2:"):format(moment, last_line_on_screen))
      ---@type string[]
      local expected_coloured = {}
      for line = 2, last_line_on_screen do
        expected_coloured[#expected_coloured + 1] = ('line %d: "k%d" in JsonlRecordKey'):format(line, line - 1)
        expected_coloured[#expected_coloured + 1] = ('line %d: "value %d" in JsonlRecordString'):format(line, line - 1)
      end
      assert_deep_eq(coloured_next, expected_coloured, moment .. ", coloured text of record 2, in its first redraw:")
    else
      local message = decoder_message(moved_to.record)
      assert_deep_eq(_J.preview_lines(preview_window), { message }, moment .. ", the body of record 2:")
      assert_bytes_on_screen(preview_window, 1, 1, #message, moment .. ", the decoder's message")
      assert_deep_eq(coloured_next, {}, moment .. ", coloured text of the decoder's message, in its first redraw:")
    end
    assert_redraws_raised_nothing_or_printed()
  end
end)

test("the next record is unfolded after zM: with focus in the preview's window, zM on a record of forty members puts every line but its first and last into one closed fold, and G puts the preview's cursor on its last line, past the preview's window; back in the file, moving the cursor to the next record, nested three deep and longer than the preview's window, shows that record from its first line after a redraw, with the preview's cursor on it, and no line of it in a closed fold; focus stays in the file's window throughout; nothing is raised or printed", function()
  -- 42 lines, longer than the preview's window, so that its last line, where
  -- `G` leaves the cursor, is past the window's height in the next record.
  local record = json_object_of_members(40)
  -- Twelve members of two members each, `"x"` an array of two: 86 lines,
  -- longer than the preview's window, with folds three deep, each of two
  -- lines or more (`:help 'foldminlines'`).
  ---@type string[]
  local members = {}
  for number = 1, 12 do
    members[number] = ('"k%d":{"x":[1,2],"y":%d}'):format(number, number)
  end
  local next_record = "{" .. table.concat(members, ",") .. "}"
  local next_lines = formatted_lines(next_record)
  local file_window, file_buffer, preview_window = open_file_with_preview_shown({ record, next_record }, 1)
  forget_errors_and_messages()

  -- zM is typed with the cursor on the first line, in no fold, which it
  -- does not report (`:help zM`); G only afterwards.
  enter_the_preview(preview_window)
  type_keys("zM")
  assert_every_line_but_the_first_and_last_in_one_closed_fold(preview_window, "a record of forty members, after zM,")
  type_keys("G<C-w>h")
  assert_deep_eq(vim.api.nvim_win_get_cursor(preview_window), { 42, 0 }, "preview cursor after zM and G:")
  _H.assert_true(
    42 > vim.api.nvim_win_get_height(preview_window),
    "the preview's cursor is past the preview's window:"
  )
  assert_focus_in_the_file(file_window, file_buffer, { 1, 0 }, "after zM, G and <C-w>h,")

  move_to_the_next_record_with_focus_in_the_file(file_window, file_buffer, preview_window, 2, next_lines, "after zM and G,")
  _H.assert_true(
    #next_lines > vim.api.nvim_win_get_height(preview_window),
    "the next record is longer than the preview's window:"
  )
  -- The first line a window shows is brought to its cursor by a redraw, and
  -- `line("w0")` reads it then; `getwininfo()` kept 1 for a window that a
  -- redraw scrolled to its cursor further down.
  vim.cmd.redraw()
  assert_eq(vim.fn.line("w0", preview_window), 1, "first line the preview shows after a redraw:")
  assert_deep_eq(vim.api.nvim_win_get_cursor(preview_window), { 1, 0 }, "preview cursor:")
  assert_every_fold_open(preview_window, 3, "the next record,")
  assert_redraws_raised_nothing_or_printed()
end)

test('the next record is unfolded after zR on a shallower record: with focus in the preview\'s window, zR on {"a":{"b":1,"c":2},"d":"x"}, nested two deep, leaves the preview\'s \'foldlevel\' 2; back in the file, moving the cursor to {"a":{"b":{"c":{"d":{"e":1,"f":2}}}}}, nested five deep, shows that record with no line of it in a closed fold; the same after zM then zR; focus stays in the file\'s window throughout; nothing is raised or printed', function()
  -- Its deepest lines have fold level 2, which zR makes the window's
  -- 'foldlevel' (`:help zR`).
  local shallow_record = '{"a":{"b":1,"c":2},"d":"x"}'
  -- Its lines of fold levels 3 to 5, six lines, would be one closed fold
  -- under a 'foldlevel' of 2 (`:help fold-foldlevel`, `:help 'foldminlines'`).
  local deep_record = '{"a":{"b":{"c":{"d":{"e":1,"f":2}}}}}'
  local deep_lines = formatted_lines(deep_record)
  local file_window, file_buffer, preview_window =
    open_file_with_preview_shown({ shallow_record, deep_record, shallow_record, deep_record }, 1)
  forget_errors_and_messages()

  ---@type string[][]
  local keys_of_each_pass = { { "zR" }, { "zM", "zR" } }
  for pass, keys in ipairs(keys_of_each_pass) do
    local shallow_number = 2 * pass - 1
    local moment = ("after %s on record %d,"):format(table.concat(keys, " and "), shallow_number)
    if pass > 1 then
      move_in_the_file("j")
      wait_for_preview_lines(preview_window, formatted_lines(shallow_record))
    end
    -- Typed with the preview's cursor on the first line, in no fold, which
    -- neither key reports (`:help zM`).
    type_in_the_preview_and_come_back(
      file_window,
      file_buffer,
      preview_window,
      table.concat(keys),
      { shallow_number, 0 },
      moment
    )
    assert_eq(
      vim.api.nvim_get_option_value("foldlevel", { win = preview_window, scope = "local" }),
      2,
      moment .. " the preview's 'foldlevel':"
    )

    move_to_the_next_record_with_focus_in_the_file(
      file_window,
      file_buffer,
      preview_window,
      shallow_number + 1,
      deep_lines,
      moment
    )
    assert_every_fold_open(preview_window, 5, moment .. " the next record,")
  end
  assert_nothing_raised_or_printed()
end)

test('the next record is unfolded after single folds were closed: with focus in the preview\'s window, za on the line of "b" in {"a":{"b":1,"c":2},"e":"x"} closes the lines of "b" and "c" into one fold; back in the file, a TextChanged with the record\'s text unchanged writes no lines and leaves that fold closed; the record edited in the file into {"a":{"b":7,"c":2},"e":"x"}, of the same shape, is shown with no line of it in a closed fold; with that fold closed again, moving the cursor to {"a":{"b":3,"c":4},"e":"y"}, of the same shape, shows it with no line of it in a closed fold; focus stays in the file\'s window throughout; nothing is raised or printed', function()
  -- The three records have the same shape: the same lines but for their
  -- values, so a fold closed in one still fits the lines of the next. Lines
  -- of another shape open it whatever the preview does.
  local record = '{"a":{"b":1,"c":2},"e":"x"}'
  local edited_record = '{"a":{"b":7,"c":2},"e":"x"}'
  local next_record = '{"a":{"b":3,"c":4},"e":"y"}'
  local file_window, file_buffer, preview_window = open_file_with_preview_shown({ record, next_record }, 1)
  local preview_buffer = vim.api.nvim_win_get_buf(preview_window)
  -- The lines of "b" and "c", lines 3 and 4, in one closed fold.
  ---@type integer[]
  local closed_by_za = { -1, -1, 3, 3, -1, -1, -1 }
  forget_errors_and_messages()

  -- Typed on line 3, in a container of two lines, which `za` can close
  -- (`:help 'foldminlines'`).
  type_in_the_preview_and_come_back(
    file_window,
    file_buffer,
    preview_window,
    "3Gza",
    { 1, 0 },
    record .. ", after za and <C-w>h,"
  )
  assert_closed_folds(preview_window, closed_by_za, record .. ", after za on line 3,")

  -- A request the event started would write its lines only once it returns,
  -- so every request is waited for before the change count is read.
  local change_count = vim.api.nvim_buf_get_changedtick(preview_buffer)
  local requests = _J.count_worker_requests_during(function()
    vim.api.nvim_exec_autocmds("TextChanged", {})
  end)
  _J.wait_for_every_request_to_return(requests)
  assert_eq(requests.started, 0, "after TextChanged, worker requests started:")
  assert_preview_unchanged(preview_window, preview_buffer, formatted_lines(record), change_count, "after TextChanged,")
  assert_closed_folds(preview_window, closed_by_za, record .. ", after TextChanged,")
  assert_focus_in_the_file(file_window, file_buffer, { 1, 0 }, record .. ", after TextChanged,")

  -- On the `1` of `"b":1`.
  vim.api.nvim_win_set_cursor(file_window, { 1, 10 })
  edit_in_the_file("r7")
  wait_for_preview_lines_with_focus_in_the_file(
    file_window,
    file_buffer,
    preview_window,
    { 1, 10 },
    formatted_lines(edited_record),
    "after the edit,"
  )
  assert_every_fold_open(preview_window, 2, edited_record .. ", the edited record,")

  -- Closed again; `0` puts the file's cursor back on its first column, where
  -- the move to the next record expects it.
  type_in_the_preview_and_come_back(
    file_window,
    file_buffer,
    preview_window,
    "3Gza",
    { 1, 10 },
    edited_record .. ", after za and <C-w>h,"
  )
  type_keys("0")
  assert_closed_folds(preview_window, closed_by_za, edited_record .. ", after za on line 3,")
  move_to_the_next_record_with_focus_in_the_file(
    file_window,
    file_buffer,
    preview_window,
    2,
    formatted_lines(next_record),
    "after za,"
  )
  assert_every_fold_open(preview_window, 2, next_record .. ", the next record,")
  assert_nothing_raised_or_printed()
end)

test('the preview folds by indentation whatever the file\'s window folds by: opened from a file\'s window whose global values are \'foldmethod\' expr with this config\'s markdown fold expression, \'foldenable\' off, or \'foldlevel\' 0, the preview\'s window has \'foldmethod\' indent and \'foldenable\' on as its local values, the fourteen lines of {"a":{"b":1,"c":2},"d":[1,[2,3]],"e":"x"} have the fold levels 0, 1, 2, 2, 1, 1, 2, 2, 3, 3, 2, 1, 1, 0 and none is in a closed fold, and with focus in the preview\'s window za on the line of "b" closes it with the line of "c" and za again opens it; focus comes back to the file\'s window; nothing is raised or printed', function()
  local record = '{"a":{"b":1,"c":2},"d":[1,[2,3]],"e":"x"}'
  -- The values a window that held a note, or a panel of the vault, carries
  -- as its global values, which the preview's window takes when it is split
  -- off the file's (`:help local-options`); written as global values, since
  -- a local value alone would not reach the preview.
  ---@type { what: string, values: JsonlWindowOptionValues }[]
  local editor_values = {
    -- What this config's markdown filetype plugin writes with `:set`.
    {
      what = "'foldmethod' expr with the markdown fold expression",
      values = { foldmethod = "expr", foldexpr = "v:lua.vim.treesitter.foldexpr()" },
    },
    -- Without folding the preview would show every line at level 0
    -- (`:help 'foldenable'`).
    { what = "'foldenable' off", values = { foldenable = false } },
    -- 0 closes every fold (`:help 'foldlevel'`).
    { what = "'foldlevel' 0", values = { foldlevel = 0 } },
  }
  for _, editor in ipairs(editor_values) do
    with_editor_window_options(editor.values, function()
      -- A file of its own each time, which closes the preview before, so
      -- that the preview's window is split off this file's window.
      local file_window = open_jsonl_file({ record }, 1)
      local file_buffer = vim.api.nvim_win_get_buf(file_window)
      assert_deep_eq(
        window_option_values(file_window, "global", vim.tbl_keys(editor.values)),
        editor.values,
        editor.what .. ", the file's window's global values:"
      )
      forget_errors_and_messages()
      local preview_window = open_preview()
      wait_for_preview_lines(preview_window, formatted_lines(record))
      assert_eq(vim.api.nvim_get_current_win(), file_window, editor.what .. ", focus once the record appears:")

      assert_deep_eq(
        window_option_values(preview_window, "local", { "foldenable", "foldmethod" }),
        { foldenable = true, foldmethod = "indent" },
        editor.what .. ", the preview's window's local values:"
      )
      -- Read before `za`: on an open fold it sets 'foldenable' (`:help za`),
      -- so a preview that left folding off would fold from then on.
      assert_deep_eq(
        fold_answer_of_each_line(preview_window, vim.fn.foldlevel),
        { 0, 1, 2, 2, 1, 1, 2, 2, 3, 3, 2, 1, 1, 0 },
        editor.what .. ", fold levels of the record's lines:"
      )
      assert_no_line_in_a_closed_fold(preview_window, editor.what .. ", when the record appears,")

      -- Typed on line 3, in a container of two lines. The folds are read
      -- back in the file's window: the editor's values are put back in the
      -- current window.
      type_in_the_preview_and_come_back(
        file_window,
        file_buffer,
        preview_window,
        "3Gza",
        { 1, 0 },
        editor.what .. ", after za and <C-w>h,"
      )
      assert_closed_folds(
        preview_window,
        { -1, -1, 3, 3, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1 },
        editor.what .. ", after za on line 3,"
      )
      type_in_the_preview_and_come_back(
        file_window,
        file_buffer,
        preview_window,
        "za",
        { 1, 0 },
        editor.what .. ", after za again and <C-w>h,"
      )
      assert_no_line_in_a_closed_fold(preview_window, editor.what .. ", after za again,")
      assert_nothing_raised_or_printed()
    end)
  end
end)

test("the file's window and later windows keep their own folding: opened from a file's window whose global values are 'foldmethod' marker, 'foldlevel' 1 and 'foldenable' off and whose local values are 'foldmethod' manual, 'foldlevel' 3 and 'foldenable' off, the file's window has those same local and global values once the record appears and once <leader>jr in the file has closed the preview, and a window split off the preview's window, or off the file's, onto another buffer has the file's window's global values, never 'foldmethod' indent or the preview's fold level; focus stays in the file's window; nothing is raised or printed", function()
  -- Each global value differs from the preview's 'foldmethod' indent,
  -- 'foldlevel' 20 and 'foldenable' on, so a plain write of the preview's
  -- values, which sets a window's global values too, shows in a window split
  -- off it, and a write into the file's window's global values shows there
  -- (`:help local-options`, `:help vim.wo`).
  ---@type JsonlWindowOptionValues
  local editor = { foldenable = false, foldlevel = 1, foldmethod = "marker" }
  with_editor_window_options(editor, function()
    local record = '{"a":{"b":1,"c":2},"e":"x"}'
    local file_window = open_jsonl_file({ record }, 1)
    local file_buffer = vim.api.nvim_win_get_buf(file_window)
    -- Written once the file is open, which gives its window the global
    -- values as local values too. 'foldmethod' and 'foldlevel' differ from
    -- the global values, so a local value swapped for a global one shows,
    -- and none is the preview's; 'foldenable' has only two values, and off
    -- is the one that is not the preview's.
    ---@type JsonlWindowOptionValues
    local file_local = { foldenable = false, foldlevel = 3, foldmethod = "manual" }
    for name, value in pairs(file_local) do
      vim.api.nvim_set_option_value(name, value, { win = file_window, scope = "local" })
    end
    local file_window_before = file_window_as_shown(file_window)
    assert_deep_eq(
      { file_window_before.local_values, file_window_before.global_values },
      { file_local, editor },
      "before <leader>jr, the file's window's local and global values:"
    )
    forget_errors_and_messages()

    local preview_window = open_preview()
    wait_for_preview_lines(preview_window, formatted_lines(record))
    -- The preview really folds by its own values, so the file's window
    -- keeping its own is not for want of any write.
    assert_deep_eq(
      window_option_values(preview_window, "local", { "foldmethod" }),
      { foldmethod = "indent" },
      "the preview's window's local values:"
    )
    assert_focus_in_the_file(file_window, file_buffer, { 1, 0 }, "once the record appears,")
    assert_file_window_as_it_was(file_window, file_window_before, "once the record appears,")

    for _, later in ipairs(windows_split_off_onto_another_buffer(preview_window, file_window)) do
      assert_deep_eq(
        window_option_values(later.window, "local", vim.tbl_keys(editor)),
        editor,
        later.moment .. "its local values:"
      )
    end

    close_the_preview(preview_window, "<leader>jr in the file", "after <leader>jr,")
    _J.run_scheduled_callbacks()
    assert_focus_in_the_file(file_window, file_buffer, { 1, 0 }, "once the preview has closed,")
    assert_file_window_as_it_was(file_window, file_window_before, "once the preview has closed,")
    assert_nothing_raised_or_printed()
  end)
end)

test('the fold unit is two spaces whatever \'shiftwidth\' says: with the editor\'s \'shiftwidth\' 4, and with 0, which means \'tabstop\' 8, the fourteen lines of {"a":{"b":1,"c":2},"d":[1,[2,3]],"e":"x"} have the fold levels 0, 1, 2, 2, 1, 1, 2, 2, 3, 3, 2, 1, 1, 0 in the preview\'s window, read there with focus in the file\'s; once the record appears the editor\'s global \'shiftwidth\' and the file\'s buffer\'s are what they were; nothing is raised or printed', function()
  local record = '{"a":{"b":1,"c":2},"d":[1,[2,3]],"e":"x"}'
  -- Each effective unit differs from the formatter's 2, so a preview that
  -- set no unit of its own shows other levels (`:help fold-indent`), and a
  -- `:set` write of 2, which sets the global value as well as the current
  -- buffer's, shows in the editor's value and in the file's buffer's, the
  -- current one when the preview opens (`:help local-options`, `:help vim.bo`).
  ---@type { shiftwidth: integer, effective: integer }[]
  local widths = { { shiftwidth = 4, effective = 4 }, { shiftwidth = 0, effective = 8 } }
  for _, width in ipairs(widths) do
    local what = ("'shiftwidth' %d,"):format(width.shiftwidth)
    with_editor_window_options({ shiftwidth = width.shiftwidth }, function()
      local file_window = open_jsonl_file({ record }, 1)
      local file_buffer = vim.api.nvim_win_get_buf(file_window)
      ---@type { editor: integer, file: integer }
      local values_before = { editor = vim.go.shiftwidth, file = vim.bo[file_buffer].shiftwidth }
      assert_deep_eq(
        values_before,
        { editor = width.shiftwidth, file = width.shiftwidth },
        what .. " before <leader>jr, the editor's global 'shiftwidth' and the file's buffer's:"
      )
      assert_eq(
        vim.api.nvim_win_call(file_window, vim.fn.shiftwidth),
        width.effective,
        what .. " the unit in the file's window, as shiftwidth() gives it:"
      )
      forget_errors_and_messages()
      local preview_window = open_preview()
      wait_for_preview_lines(preview_window, formatted_lines(record))
      assert_fold_levels_read_from_the_file(
        file_window,
        preview_window,
        { 0, 1, 2, 2, 1, 1, 2, 2, 3, 3, 2, 1, 1, 0 },
        what .. " the record,"
      )
      ---@type { editor: integer, file: integer }
      local values_after = { editor = vim.go.shiftwidth, file = vim.bo[file_buffer].shiftwidth }
      assert_deep_eq(
        values_after,
        values_before,
        what .. " once the record appears, the editor's global 'shiftwidth' and the file's buffer's:"
      )
      assert_nothing_raised_or_printed()
    end)
  end
end)

test('a trimmed array\'s marker line folds with its items: in {"items":[1,…,9999],"n":1} the marker line `… 9,979 more items`, indented like the twenty items above it, has their fold level 2, read in the preview\'s window with focus in the file\'s, and no fold of its own; with focus in the preview\'s window za on the line of the first item closes the items and the marker line into one fold, the lines `"items": [` and `],` staying out of it; in {"a":"x","text":"…","b":{"c":1,"t":"…","d":2},"n":1}, whose two strings are 5 characters longer than the formatter\'s default limit, each line that ends in a cut string\'s marker has the fold level its indent gives it, like the lines around it; nothing is raised or printed', function()
  local shown_items = json_formatter.DEFAULT_LIMITS.array_items
  local trimmed_record = '{"items":' .. _J.json_array_of_numbers(shown_items + 9979) .. ',"n":1}'
  local shown_characters = json_formatter.DEFAULT_LIMITS.string_characters
  local cut = ("z"):rep(shown_characters + 5)
  local cut_record = '{"a":"x","text":"' .. cut .. '","b":{"c":1,"t":"' .. cut .. '","d":2},"n":1}'
  local file_window, file_buffer, preview_window = open_file_with_preview_shown({ trimmed_record, cut_record }, 1)
  forget_errors_and_messages()

  -- `{`, `"items": [`, the items shown, then the marker line. The line
  -- numbers typed below are taken from these lines.
  local first_item_line = 3
  local marker_line = shown_items + 3
  local lines = formatted_lines(trimmed_record)
  ---@type (string|integer)[]
  local around_the_marker = { lines[marker_line - 1], lines[marker_line], lines[marker_line + 1], #lines }
  assert_deep_eq(
    around_the_marker,
    { ("    %d,"):format(shown_items), "    … 9,979 more items", "  ],", marker_line + 3 },
    "the last item shown, the marker line, the line below it and the line count:"
  )

  -- Indentation folding gives a line its indent divided by the fold unit,
  -- 2 (`:help fold-indent`). The whole list is compared, so a marker line
  -- at a level of its own, deeper or shallower than the items, fails it.
  ---@type integer[]
  local levels = { 0, 1 }
  for line = first_item_line, marker_line do
    levels[line] = 2
  end
  vim.list_extend(levels, { 1, 1, 0 })
  assert_fold_levels_read_from_the_file(file_window, preview_window, levels, "the trimmed record,")

  -- On an open fold za closes one level (`:help za`): typed on an item, not
  -- on the marker line, whose own fold it would close whatever its level.
  type_in_the_preview_and_come_back(
    file_window,
    file_buffer,
    preview_window,
    first_item_line .. "Gza",
    { 1, 0 },
    "after za and <C-w>h,"
  )
  assert_one_closed_fold(preview_window, #lines, first_item_line, marker_line, ("after za on line %d,"):format(first_item_line))

  -- A cut string's marker ends its string's line and leaves its indent as
  -- it is.
  move_in_the_file("j")
  local cut_lines = formatted_lines(cut_record)
  wait_for_preview_lines(preview_window, cut_lines)
  local shown = ("z"):rep(shown_characters)
  ---@type string[]
  local lines_with_a_cut_string = { cut_lines[3], cut_lines[6] }
  assert_deep_eq(
    lines_with_a_cut_string,
    {
      '  "text": "' .. shown .. '",  … 5 more characters',
      '    "t": "' .. shown .. '",  … 5 more characters',
    },
    "lines 3 and 6 of the record with cut strings:"
  )
  assert_fold_levels_read_from_the_file(
    file_window,
    preview_window,
    { 0, 1, 1, 1, 2, 2, 2, 1, 1, 0 },
    "the cut record,"
  )
  assert_nothing_raised_or_printed()
end)

test('the preview keeps its own filetype and no parser, coloured and folded: with syntax highlighting on, a treesitter highlighter started on the filetype event of every filetype that has a parser and two language servers standing in, the preview of {"a":{"b":1,"c":2},"d":[1,[2,3]],"e":"x"}, drawn in its colours with its fold levels, has the filetype jsonl-record, no highlighter, no parser created for it, \'syntax\' jsonl-record and no syntax item, and no client attached, while the file\'s buffer is highlighted, given a parser and has both clients; the config\'s treesitter plugin then registers the json parser for jsonl, none for jsonl-record, and names jsonl-record in none of its spec and setup options; nothing is raised or printed', function()
  local record = '{"a":{"b":1,"c":2},"d":[1,[2,3]],"e":"x"}'
  -- Neovim turns syntax highlighting on by default (`:help :syntax-enable`)
  -- and `-u NONE` skips it (`:help -u`). On, it sets a buffer's 'syntax' to
  -- its filetype on the filetype event, unless a treesitter highlighter is
  -- on the buffer ($VIMRUNTIME/syntax/syntax.vim), and 'syntax' loads the
  -- syntax file of that name (`:help 'syntax'`).
  vim.cmd("syntax enable")
  -- Every parser is a `LanguageTree`, which `get_parser()` creates when
  -- needed (`:help vim.treesitter.get_parser()`) and `vim.treesitter.start()`
  -- gets from it, both through `LanguageTree.new()`. A buffer is recorded
  -- once one is made for it: an attempt that raises makes none.
  local real_new = vim.treesitter.languagetree.new
  ---@type integer[]
  local buffers_given_a_parser = {}
  ---@param source integer|string
  ---@param lang string
  ---@param opts? vim.treesitter.LanguageTree.new.Opts
  ---@return vim.treesitter.LanguageTree
  ---@diagnostic disable-next-line: duplicate-set-field
  vim.treesitter.languagetree.new = function(source, lang, opts)
    local parser = real_new(source, lang, opts)
    if type(source) == "number" then
      table.insert(buffers_given_a_parser, source)
    end
    return parser
  end

  local ok, err = pcall(function()
    with_a_treesitter_highlighter_on_every_filetype_with_a_parser(function()
      ---@param server_names string[]
      with_language_servers_standing_in(function(server_names)
        local file_window = open_jsonl_file({ record }, 1)
        local file_buffer = vim.api.nvim_get_current_buf()
        _H.assert_true(vim.treesitter.highlighter.active[file_buffer] ~= nil, "a highlighter is active on the file's buffer")
        _H.assert_true(
          vim.tbl_contains(buffers_given_a_parser, file_buffer),
          "a parser was created for the file's buffer"
        )
        assert_clients_attached(file_buffer, server_names, "the file's buffer")
        forget_errors_and_messages()

        local preview_window = open_preview()
        -- Read in the first redraw that draws the record, compared once the
        -- preview's own filetype is seen to be all it has, so that a failure
        -- names that first.
        local coloured = coloured_in_the_first_redraw_of(preview_window, formatted_lines(record))
        local preview_buffer = vim.api.nvim_win_get_buf(preview_window)
        assert_eq(vim.bo[preview_buffer].filetype, "jsonl-record", "the preview's filetype:")
        _H.assert_true(
          vim.treesitter.highlighter.active[preview_buffer] == nil,
          "no highlighter is active on the preview's buffer"
        )
        _H.assert_true(
          not vim.tbl_contains(buffers_given_a_parser, preview_buffer),
          ("no parser was created for the preview's buffer %d, buffers given one: %s"):format(
            preview_buffer,
            vim.inspect(buffers_given_a_parser)
          )
        )
        assert_eq(vim.bo[preview_buffer].syntax, "jsonl-record", "the preview's 'syntax', its filetype:")
        assert_eq(
          vim.api.nvim_buf_call(preview_buffer, function()
            return vim.fn.execute("syntax list")
          end),
          "\nNo Syntax items defined for this buffer",
          "the syntax items defined in the preview's buffer (`:help :syn-list`):"
        )
        assert_deep_eq(client_names(preview_buffer), {}, "clients attached to the preview's buffer:")
        assert_deep_eq(coloured, {
          'line 2: "a" in JsonlRecordKey',
          'line 3: "b" in JsonlRecordKey',
          "line 3: 1 in JsonlRecordNumber",
          'line 4: "c" in JsonlRecordKey',
          "line 4: 2 in JsonlRecordNumber",
          'line 6: "d" in JsonlRecordKey',
          "line 7: 1 in JsonlRecordNumber",
          "line 9: 2 in JsonlRecordNumber",
          "line 10: 3 in JsonlRecordNumber",
          'line 13: "e" in JsonlRecordKey',
          'line 13: "x" in JsonlRecordString',
        }, "coloured text of the preview:")
        assert_fold_levels_read_from_the_file(
          file_window,
          preview_window,
          { 0, 1, 2, 2, 1, 1, 2, 2, 3, 3, 2, 1, 1, 0 },
          "the record,"
        )
        assert_redraws_raised_nothing_or_printed()
      end)
    end)

    ---@param treesitter_plugin JsonlTreesitterPluginSpec
    ---@param setup_options JsonlTreesitterSetupOptions
    with_the_config_treesitter_plugin_set_up(function(treesitter_plugin, setup_options)
      assert_eq(
        vim.treesitter.language.get_lang("jsonl"),
        "json",
        "parser of the jsonl filetype once the treesitter plugin is set up:"
      )
      -- A filetype nothing registers a parser for is its own language
      -- (`:help vim.treesitter.language.get_lang()`).
      assert_eq(
        vim.treesitter.language.get_lang("jsonl-record"),
        "jsonl-record",
        "parser of the jsonl-record filetype once the treesitter plugin is set up:"
      )

      --- Adds to `found` the path of each string in `value`, key or value,
      --- that holds `jsonl-record`.
      ---@param value any
      ---@param path string
      ---@param found string[]
      local function add_paths_naming_the_preview_filetype(value, path, found)
        if type(value) == "string" then
          if value:find("jsonl-record", 1, true) then
            table.insert(found, path)
          end
        elseif type(value) == "table" then
          for key, inner in pairs(value --[[@as table<any, any>]]) do
            local inner_path = ("%s.%s"):format(path, tostring(key))
            add_paths_naming_the_preview_filetype(key, inner_path .. " (key)", found)
            add_paths_naming_the_preview_filetype(inner, inner_path, found)
          end
        end
      end
      ---@type string[]
      local naming_the_preview_filetype = {}
      add_paths_naming_the_preview_filetype(treesitter_plugin, "spec", naming_the_preview_filetype)
      add_paths_naming_the_preview_filetype(setup_options, "setup", naming_the_preview_filetype)
      assert_deep_eq(
        naming_the_preview_filetype,
        {},
        "strings naming jsonl-record in the treesitter plugin's spec and setup options:"
      )
    end)
    assert_nothing_raised_or_printed()
  end)
  vim.treesitter.languagetree.new = real_new
  vim.cmd("syntax off")
  if not ok then
    error(err, 0)
  end
end)

-- The groups read off the screen where a closed fold's fold line is on it:
-- the preview's five, and `Folded`, which draws a closed fold
-- (`:help hl-Folded`), so that a cell drawn as a fold is named.
---@type string[]
local PREVIEW_HIGHLIGHT_GROUPS_AND_FOLDED = vim.list_extend({ "Folded" }, PREVIEW_HIGHLIGHT_GROUPS)

--- The text of the closed fold at line `line` of `window` as Neovim gives
--- it, evaluated in that window (`:help foldtextresult()`): empty for a line
--- in no closed fold.
---@param window integer
---@param line integer
---@return string
local function fold_text_in(window, line)
  return vim.api.nvim_win_call(window, function()
    return vim.fn.foldtextresult(line)
  end)
end

--- The entry `_J.coloured_text_on_screen` gives, read with
--- `PREVIEW_HIGHLIGHT_GROUPS_AND_FOLDED`, for the fold line of the closed
--- fold of lines `first_line` to `last_line` of `window` whose text is
--- `text`, drawn as Neovim draws a closed fold: filled to the window's
--- width with 'fillchars' `fold`, `·` by default (`:help fold-foldtext`,
--- `:help 'fillchars'`), every cell drawn in `Folded`, so none with any of
--- the five highlight groups. Compared whole, a cell of the fold line drawn
--- with one of the five groups is a run of its own.
---@param window integer
---@param first_line integer
---@param last_line integer
---@param text string
---@return string
local function fold_line_drawn_in_folded(window, first_line, last_line, text)
  local window_info = vim.fn.getwininfo(window)[1]
  local fill = ("·"):rep(window_info.width - window_info.textoff - vim.api.nvim_strwidth(text))
  return ("fold line of lines %d to %d: %s%s in Folded"):format(first_line, last_line, text, fill)
end

--- The runs of `runs`, as `_J.coloured_text_on_screen` gives them, that
--- begin with `prefix`, in order.
---@param runs string[]
---@param prefix string
---@return string[]
local function runs_beginning_with(runs, prefix)
  ---@type string[]
  local beginning_with_prefix = {}
  for _, run in ipairs(runs) do
    if vim.startswith(run, prefix) then
      beginning_with_prefix[#beginning_with_prefix + 1] = run
    end
  end
  return beginning_with_prefix
end

test('a closed fold is drawn as its fold line: with focus in the preview\'s window, za on the line of "b" in {"a":{"b":1,"c":2},"e":"x"} closes the lines of "b" and "c", and after a redraw every cell of their fold line is drawn in Folded, none with any of the five highlight groups, its text the fold\'s as Neovim gives it, while the lines above and below it are drawn in their colours as before za; nothing is raised or printed', function()
  local record = '{"a":{"b":1,"c":2},"e":"x"}'
  local file_window, file_buffer, preview_window = open_file_with_preview_shown({ record, '{"id":2}' }, 1)
  assert_deep_eq(coloured_in_the_first_redraw_of(preview_window, formatted_lines(record)), {
    'line 2: "a" in JsonlRecordKey',
    'line 3: "b" in JsonlRecordKey',
    "line 3: 1 in JsonlRecordNumber",
    'line 4: "c" in JsonlRecordKey',
    "line 4: 2 in JsonlRecordNumber",
    'line 6: "e" in JsonlRecordKey',
    'line 6: "x" in JsonlRecordString',
  }, "before za, coloured text:")
  forget_errors_and_messages()

  type_in_the_preview_and_come_back(file_window, file_buffer, preview_window, "3Gza", { 1, 0 }, "after za and <C-w>h,")
  assert_closed_folds(preview_window, { -1, -1, 3, 3, -1, -1, -1 }, "after za on line 3,")
  vim.cmd.redraw()

  assert_deep_eq(_J.coloured_text_on_screen(preview_window, PREVIEW_HIGHLIGHT_GROUPS_AND_FOLDED), {
    'line 2: "a" in JsonlRecordKey',
    fold_line_drawn_in_folded(preview_window, 3, 4, fold_text_in(preview_window, 3)),
    'line 6: "e" in JsonlRecordKey',
    'line 6: "x" in JsonlRecordString',
  }, "after za, coloured text:")
  assert_redraws_raised_nothing_or_printed()
end)

test('after zM, a redraw draws {"a":{"b":1,"c":2},"d":[1,[2,3]],"e":"x"} as its first line, the fold line of the lines between its braces, in Folded, and its last line; after zR the first redraw that shows the record\'s lines again draws them in their colours, as before zM; nothing is raised or printed', function()
  local record = '{"a":{"b":1,"c":2},"d":[1,[2,3]],"e":"x"}'
  local file_window, file_buffer, preview_window = open_file_with_preview_shown({ record, '{"id":2}' }, 1)
  local coloured_before = coloured_in_the_first_redraw_of(preview_window, formatted_lines(record))
  assert_deep_eq(coloured_before, {
    'line 2: "a" in JsonlRecordKey',
    'line 3: "b" in JsonlRecordKey',
    "line 3: 1 in JsonlRecordNumber",
    'line 4: "c" in JsonlRecordKey',
    "line 4: 2 in JsonlRecordNumber",
    'line 6: "d" in JsonlRecordKey',
    "line 7: 1 in JsonlRecordNumber",
    "line 9: 2 in JsonlRecordNumber",
    "line 10: 3 in JsonlRecordNumber",
    'line 13: "e" in JsonlRecordKey',
    'line 13: "x" in JsonlRecordString',
  }, "before zM, coloured text:")
  forget_errors_and_messages()

  type_in_the_preview_and_come_back(file_window, file_buffer, preview_window, "zM", { 1, 0 }, "after zM and <C-w>h,")
  assert_closed_folds(preview_window, { -1, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, -1 }, "after zM,")
  vim.cmd.redraw()
  -- The rows that showed the record's lines now show the fold line or
  -- nothing, so a colour read after zR is one that redraw drew.
  assert_deep_eq(
    _J.coloured_text_on_screen(preview_window, PREVIEW_HIGHLIGHT_GROUPS_AND_FOLDED),
    { fold_line_drawn_in_folded(preview_window, 2, 13, fold_text_in(preview_window, 2)) },
    "after zM, coloured text:"
  )

  type_in_the_preview_and_come_back(file_window, file_buffer, preview_window, "zR", { 1, 0 }, "after zR and <C-w>h,")
  assert_every_fold_open(preview_window, 3, "after zR,")
  vim.cmd.redraw()

  assert_deep_eq(
    _J.coloured_text_on_screen(preview_window, PREVIEW_HIGHLIGHT_GROUPS_AND_FOLDED),
    coloured_before,
    "after zR, in the first redraw, coloured text:"
  )
  assert_redraws_raised_nothing_or_printed()
end)

test('a closed fold gives its line count at the indent of the lines it hides: with focus in the preview\'s window, za on the line of "b" in {"a":{"b":1,"c":2},"e":"x"} closes the lines of "b" and "c" into a fold whose text is four spaces and +-- 2 lines, and after zM the one fold\'s text is two spaces and +-- 5 lines; after a redraw each fold line has its +-- in the screen column where the text of the first line it hides started, and is filled to the window\'s width, every cell drawn in Folded, none with any of the five highlight groups; nothing is raised or printed', function()
  local record = '{"a":{"b":1,"c":2},"e":"x"}'
  local file_window, file_buffer, preview_window = open_file_with_preview_shown({ record, '{"id":2}' }, 1)
  -- Read while every line is drawn: the position of a character in a closed
  -- fold is that of the fold line's first one (`:help screenpos()`).
  local window_info = vim.fn.getwininfo(preview_window)[1]
  local first_text_column = window_info.wincol + window_info.textoff
  local indent_of_a = vim.fn.screenpos(preview_window, 2, 3).col - first_text_column
  local indent_of_b = vim.fn.screenpos(preview_window, 3, 5).col - first_text_column
  forget_errors_and_messages()

  type_in_the_preview_and_come_back(file_window, file_buffer, preview_window, "3Gza", { 1, 0 }, "after za and <C-w>h,")
  assert_closed_folds(preview_window, { -1, -1, 3, 3, -1, -1, -1 }, "after za on line 3,")
  assert_eq(fold_text_in(preview_window, 3), "    +-- 2 lines", "after za, the fold's text:")
  vim.cmd.redraw()
  assert_deep_eq(_J.coloured_text_on_screen(preview_window, PREVIEW_HIGHLIGHT_GROUPS_AND_FOLDED), {
    'line 2: "a" in JsonlRecordKey',
    fold_line_drawn_in_folded(preview_window, 3, 4, (" "):rep(indent_of_b) .. "+-- 2 lines"),
    'line 6: "e" in JsonlRecordKey',
    'line 6: "x" in JsonlRecordString',
  }, "after za, coloured text:")

  type_in_the_preview_and_come_back(file_window, file_buffer, preview_window, "zM", { 1, 0 }, "after zM and <C-w>h,")
  assert_closed_folds(preview_window, { -1, 2, 2, 2, 2, 2, -1 }, "after zM,")
  assert_eq(fold_text_in(preview_window, 2), "  +-- 5 lines", "after zM, the fold's text:")
  vim.cmd.redraw()
  assert_deep_eq(
    _J.coloured_text_on_screen(preview_window, PREVIEW_HIGHLIGHT_GROUPS_AND_FOLDED),
    { fold_line_drawn_in_folded(preview_window, 2, 6, (" "):rep(indent_of_a) .. "+-- 5 lines") },
    "after zM, coloured text:"
  )
  assert_redraws_raised_nothing_or_printed()
end)

test("a fold of 4,998 lines reads +-- 4,998 lines: after zM in the preview's window on a record of one object of 4,998 members, the lines between its braces are one closed fold whose text is two spaces and +-- 4,998 lines, its count grouped in thousands as the formatter's trim markers group theirs; nothing is raised or printed", function()
  local record = json_object_of_members(4998)
  local lines = formatted_lines(record)
  local file_window = open_jsonl_file({ record }, 1)
  local file_buffer = vim.api.nvim_win_get_buf(file_window)
  local preview_window = open_preview()
  wait_for_many_preview_lines(preview_window, lines)
  forget_errors_and_messages()

  type_in_the_preview_and_come_back(file_window, file_buffer, preview_window, "zM", { 1, 0 }, "after zM and <C-w>h,")
  ---@type integer[]
  local closed_fold = vim.api.nvim_win_call(preview_window, function()
    return { vim.fn.foldclosed(2), vim.fn.foldclosedend(2) }
  end)
  assert_deep_eq(closed_fold, { 2, #lines - 1 }, "after zM, foldclosed() and foldclosedend() of the second line:")
  assert_eq(fold_text_in(preview_window, 2), "  +-- 4,998 lines", "after zM, the fold's text:")
  assert_nothing_raised_or_printed()
end)

test('a fold of one line that wraps over two screen rows reads +-- 1 line: with focus in the preview\'s window, zc on the line of "s" in {"s":"word word … end"}, which takes two rows of the preview\'s window, closes that line alone into a fold whose text is two spaces and +-- 1 line; nothing is raised or printed', function()
  local record = '{"s":"' .. ("word "):rep(12) .. 'end"}'
  local file_window, file_buffer, preview_window = open_file_with_preview_shown({ record, '{"id":2}' }, 1)
  -- With 'foldminlines' at its default of one a fold of one line can be
  -- closed only when it takes two screen rows or more (`:help 'foldminlines'`).
  assert_eq(
    vim.api.nvim_win_text_height(preview_window, { start_row = 1, end_row = 1 }).all,
    2,
    "screen rows the line of \"s\" takes:"
  )
  forget_errors_and_messages()

  type_in_the_preview_and_come_back(file_window, file_buffer, preview_window, "2Gzc", { 1, 0 }, "after zc and <C-w>h,")
  assert_closed_folds(preview_window, { -1, 2, -1 }, "after zc on line 2,")
  assert_eq(fold_text_in(preview_window, 2), "  +-- 1 line", "after zc, the fold's text:")
  assert_nothing_raised_or_printed()
end)

test('opened from a window whose global \'foldtext\' is another expression, the one this config\'s markdown filetype plugin writes, the preview shows its own fold text: za on the line of "b" in {"a":{"b":1,"c":2},"e":"x"} gives four spaces and +-- 2 lines; the file\'s window keeps its local and global \'foldtext\', and a window split off the preview\'s window, or off the file\'s, onto another buffer has the file\'s window\'s global \'foldtext\', never the preview\'s; focus stays in the file\'s window; nothing is raised or printed', function()
  -- ftplugin/markdown.lua writes it with a plain `vim.wo` write, which sets
  -- the window's global value too (`:help vim.wo`), the value the preview's
  -- window, split off the file's, takes on its buffer (`:help local-options`).
  -- No such function exists under `-u NONE`: the fold line of a fold whose
  -- text it gave would read `0`, since errors in 'foldtext' are ignored
  -- (`:help fold-foldtext`).
  ---@type JsonlWindowOptionValues
  local editor = { foldtext = "v:lua.MarkdownFoldText()" }
  with_editor_window_options(editor, function()
    local record = '{"a":{"b":1,"c":2},"e":"x"}'
    local file_window = open_jsonl_file({ record }, 1)
    local file_buffer = vim.api.nvim_win_get_buf(file_window)
    local file_local = window_option_values(file_window, "local", { "foldtext" })
    assert_deep_eq(
      window_option_values(file_window, "global", { "foldtext" }),
      editor,
      "before <leader>jr, the file's window's global 'foldtext':"
    )
    forget_errors_and_messages()

    local preview_window = open_preview()
    wait_for_preview_lines(preview_window, formatted_lines(record))
    type_in_the_preview_and_come_back(file_window, file_buffer, preview_window, "3Gza", { 1, 0 }, "after za and <C-w>h,")
    assert_closed_folds(preview_window, { -1, -1, 3, 3, -1, -1, -1 }, "after za on line 3,")
    assert_eq(fold_text_in(preview_window, 3), "    +-- 2 lines", "after za, the fold's text:")
    assert_deep_eq(
      { window_option_values(file_window, "local", { "foldtext" }), window_option_values(file_window, "global", { "foldtext" }) },
      { file_local, editor },
      "the file's window's local and global 'foldtext':"
    )

    for _, later in ipairs(windows_split_off_onto_another_buffer(preview_window, file_window)) do
      assert_deep_eq(window_option_values(later.window, "local", { "foldtext" }), editor, later.moment .. "its local 'foldtext':")
    end
    assert_focus_in_the_file(file_window, file_buffer, { 1, 0 }, "once the windows are split off,")
    assert_nothing_raised_or_printed()
  end)
end)

test("<leader>jR in the file, with the preview open on the second record of the fixture file shown trimmed in 2 places, leaves the preview's buffer holding exactly the lines the formatter gives the record's text with no limits: all 30 items of its array and no line holding a trim marker; the key adds and removes no window and is mapped in Normal mode, local to the JSONL buffer, with its description; nothing is raised or printed", function()
  local _, full_lines_of_record = forms_of_the_fixture_record()
  local _, _, preview_window = open_file_with_preview_shown(_J.FIXTURE_FILE_RECORDS, 2)
  local windows_before = vim.api.nvim_list_wins()
  local mappings = mappings_beginning_with_leader_j()
  forget_errors_and_messages()

  _J.press_full_record_key_and_wait_for(preview_window, full_lines_of_record)

  assert_deep_eq(vim.api.nvim_list_wins(), windows_before, "windows after <leader>jR:")
  -- An item's line is its number, indented, with a comma unless it is last.
  ---@type table<string, boolean>
  local is_shown_alone_on_a_line = {}
  for _, line in ipairs(_J.preview_lines(preview_window)) do
    is_shown_alone_on_a_line[(vim.trim(line):gsub(",$", ""))] = true
    _H.assert_false(line:find("…", 1, true), "a trim marker in the preview's line " .. line:sub(1, 60) .. ":")
  end
  for item = 1, 30 do
    _H.assert_true(is_shown_alone_on_a_line[tostring(item)], "item " .. item .. " of the array among the preview's lines:")
  end
  assert_deep_eq(mappings, leader_j_mappings_of_a_jsonl_buffer, "mappings beginning with <leader>j in the JSONL buffer:")
  assert_nothing_raised_or_printed()
end)

test("<leader>jR on the second record of the fixture file, whose string value of 2,500 characters the trimmed form cuts, leaves that value whole on one line of the preview's buffer: the line is the key, the whole string, its closing quote and the comma before the next member, which is on the next line; the preview's window wraps that one line over more screen rows than one; nothing is raised or printed", function()
  local record = _J.FIXTURE_FILE_RECORDS[2]
  local value = vim.json.decode(record).text --[[@as string]]
  assert_eq(vim.str_utfindex(value, "utf-32"), 2500, "characters of the fixture record's string:")
  local _, _, preview_window = open_file_with_preview_shown(_J.FIXTURE_FILE_RECORDS, 2)
  -- The case is about a string the trimmed form cuts: in the trimmed form no
  -- line holds it whole.
  for _, line in ipairs(_J.preview_lines(preview_window)) do
    _H.assert_false(line:find(value, 1, true), "the whole string in the trimmed form's line " .. line:sub(1, 60) .. ":")
  end
  forget_errors_and_messages()

  _J.press_full_record_key_and_wait_for(preview_window, full_lines(record))

  assert_eq(vim.wo[preview_window].wrap, true, "the preview window's 'wrap':")
  local string_line = the_one_wrapped_line_holding(preview_window, value, "in full form,")
  local lines = _J.preview_lines(preview_window)
  assert_eq(lines[string_line], '  "text": "' .. value .. '",', "the string's line:")
  assert_eq(lines[string_line + 1], '  "count": 12,', "the line after the string's:")
  assert_nothing_raised_or_printed()
end)

test("<leader>jR on a record whose key is 100 characters longer than the formatter's string limit and whose string value is 2,500 characters of two, three and four bytes, both of which the trimmed form cuts with a trim marker, shows the key and the string whole, each on its one line of the preview's buffer, with no character cut in two and no line holding a trim marker; nothing is raised or printed", function()
  local key = ("k"):rep(json_formatter.DEFAULT_LIMITS.string_characters + 100)
  local value = ("é"):rep(1300) .. ("日"):rep(800) .. ("😀"):rep(400)
  assert_eq(vim.str_utfindex(value, "utf-32"), 2500, "characters of the string:")
  local record = '{"' .. key .. '":1,"text":"' .. value .. '","n":2}'
  local expected = { "{", '  "' .. key .. '": 1,', '  "text": "' .. value .. '",', '  "n": 2', "}" }
  -- Were the key and the string whole in the trimmed form too, the case would
  -- pass with the trimmed form shown.
  local trimmed = formatted_lines(record)
  _H.assert_true(trimmed[2]:find("… 100 more characters", 1, true), "the trimmed form cuts the key: " .. trimmed[2]:sub(-60))
  _H.assert_true(trimmed[3]:find("… 500 more characters", 1, true), "the trimmed form cuts the string: " .. trimmed[3]:sub(-60))
  assert_full_record_key_shows(record, expected)
end)

test("<leader>jR on a record whose array of 31 items holds, as its 25th item, an object with an array of 32 items, whose own 25th item is an array of 33 items, and a string of 2,600 characters, all of it past what the trimmed form shows, leaves no trim marker on any line: every item of the three arrays and the whole string, each item past the 20th at the indent of the first 20, the object and the arrays inside it spread over lines of their own, the lines exactly those the formatter gives the record's text with no limits; nothing is raised or printed", function()
  -- Longer than the fixture record's array of 30 items and string of 2,500
  -- characters, so a full form trimmed at those sizes fails here.
  local text = ("t"):rep(2600)
  local record = '{"items":['
    .. table.concat(vim.fn.range(1, 24), ",")
    .. ',{"inner":['
    .. table.concat(vim.fn.range(101, 124), ",")
    .. ",["
    .. table.concat(vim.fn.range(201, 233), ",")
    .. "],"
    .. table.concat(vim.fn.range(126, 132), ",")
    .. '],"text":"'
    .. text
    .. '"},'
    .. table.concat(vim.fn.range(26, 31), ",")
    .. "]}"
  ---@type string[]
  local expected = { "{", '  "items": [' }
  vim.list_extend(expected, item_lines(1, 24, "    "))
  vim.list_extend(expected, { "    {", '      "inner": [' })
  vim.list_extend(expected, item_lines(101, 124, "        "))
  table.insert(expected, "        [")
  vim.list_extend(expected, item_lines(201, 232, "          "))
  vim.list_extend(expected, { "          233", "        ]," })
  vim.list_extend(expected, item_lines(126, 131, "        "))
  vim.list_extend(expected, { "        132", "      ],", '      "text": "' .. text .. '"', "    }," })
  vim.list_extend(expected, item_lines(26, 30, "    "))
  vim.list_extend(expected, { "    31", "  ]", "}" })
  -- The trimmed form shows none of what this case is about: past the 20th
  -- item of the outer array it shows one trim marker and nothing of the
  -- object, its arrays or its string.
  assert_eq(trimmed_places(record), 1, "the record's trimmed places:")
  assert_full_record_key_shows(record, expected)
end)

test("<leader>jR pressed again in the file on the second record of the fixture file, shown in full form, leaves the preview's buffer holding exactly the lines it held before the first press, the formatter's with its default limits, trim markers included; a third press shows the full form again and a fourth the trimmed form; each press raises the preview's change count by 1, the cursor stays on record 2 and the title names record 2 of 3; the windows are the ones from before the first press; nothing is raised or printed", function()
  local trimmed_lines_of_record, full_lines_of_record = forms_of_the_fixture_record()
  local file_window, _, preview_window = open_file_with_preview_shown(_J.FIXTURE_FILE_RECORDS, 2)
  local preview_buffer = vim.api.nvim_win_get_buf(preview_window)
  local windows_before = vim.api.nvim_list_wins()
  forget_errors_and_messages()

  -- open_file_with_preview_shown waited for exactly the trimmed lines: they
  -- are the lines the preview held before the first press.
  ---@type string[][]
  local lines_after_each_press = { full_lines_of_record, trimmed_lines_of_record, full_lines_of_record, trimmed_lines_of_record }
  for press, expected in ipairs(lines_after_each_press) do
    local change_count = vim.api.nvim_buf_get_changedtick(preview_buffer)
    _J.press_full_record_key_and_wait_for(preview_window, expected)
    -- One write per press: no other record was shown in between.
    assert_eq(vim.api.nvim_buf_get_changedtick(preview_buffer), change_count + 1, "the preview's change count after press " .. press .. ":")
    assert_deep_eq(vim.api.nvim_win_get_cursor(file_window), { 2, 0 }, "the file's cursor after press " .. press .. ":")
    assert_eq(record_and_count_in_title(preview_window), "record 2 of 3", "the record named in the title after press " .. press .. ":")
    assert_deep_eq(vim.api.nvim_list_wins(), windows_before, "windows after press " .. press .. ":")
  end
  assert_nothing_raised_or_printed()
end)

test("after <leader>jR in the file focus stays in the file's window, on the same record and column, in Normal mode, right after the key and once the full form has arrived, and so it does for the press that returns to the trimmed form; nothing is raised or printed", function()
  local trimmed_lines_of_record, full_lines_of_record = forms_of_the_fixture_record()
  local file_window, file_buffer, preview_window = open_file_with_preview_shown(_J.FIXTURE_FILE_RECORDS, 2)
  put_the_cursor_in_column_5_of_record_2(file_window)
  forget_errors_and_messages()

  ---@type string[][]
  local lines_after_each_press = { full_lines_of_record, trimmed_lines_of_record }
  for press, expected in ipairs(lines_after_each_press) do
    type_keys("<leader>jR")
    wait_for_preview_lines_with_focus_in_the_file(
      file_window,
      file_buffer,
      preview_window,
      { 2, 5 },
      expected,
      "after press " .. press .. ","
    )
  end
  assert_nothing_raised_or_printed()
end)

test("a motion typed directly after <leader>jR in the file moves the cursor in the file, not in the preview", function()
  local file_window = open_file_with_preview_shown(_J.FIXTURE_FILE_RECORDS, 2)

  type_keys("<leader>jR")
  -- Typed at once, before the full form can arrive.
  type_keys("j")

  assert_eq(vim.api.nvim_get_current_win(), file_window, "current window:")
  assert_deep_eq(vim.api.nvim_win_get_cursor(file_window), { 3, 0 }, "cursor in the file:")
end)

---@class JsonlPreviewAsLaidOut
---@field layout any[] the windows and their order, as `winlayout()` gives them
---@field widths string[] the width of each window of the tab page
---@field buffer integer? the buffer the preview's window shows, given with ids only
---@field buffer_count integer how many buffers there are, unlisted ones too
---@field name string the name of that buffer
---@field filetype string its 'filetype'
---@field listed boolean its 'buflisted'
---@field modifiable boolean its 'modifiable'
---@field window_options JsonlWindowOptionValues the preview window's own options, as `:setlocal` shows them
---@field autocommands string[] every autocommand on every event

--- What a user sees of `preview_window` and its buffer, and every
--- autocommand. With `with_ids`, each window is its id, the buffer its
--- number and each autocommand line begins with its id: window ids and
--- buffer numbers do not change in a session (`:help window-ID`,
--- `:help buffer-reuse`), so equal ones are the same window and buffer.
--- Without, each window and each autocommand's buffer is the name of its
--- buffer, so that two previews opened on the same file one after the other
--- compare equal when they stand and behave alike. The window options are
--- every one the preview writes in its window when it opens.
---@param preview_window integer
---@param with_ids boolean
---@return JsonlPreviewAsLaidOut
local function preview_as_laid_out(preview_window, with_ids)
  ---@param window integer
  ---@return integer|string
  local function named(window)
    return with_ids and window or vim.api.nvim_buf_get_name(vim.api.nvim_win_get_buf(window))
  end
  -- `winlayout()` gives `["leaf", {winid}]` for a window and
  -- `["row", [{nested list}]]` for windows side by side (`:help winlayout()`).
  ---@param node any[]
  ---@return any[]
  local function layout_named(node)
    if node[1] == "leaf" then
      return { "leaf", named(node[2]) }
    end
    ---@type any[]
    local children = {}
    for _, child in ipairs(node[2] --[[@as any[][] ]]) do
      children[#children + 1] = layout_named(child)
    end
    return { node[1], children }
  end
  ---@type string[]
  local widths = {}
  for _, window in ipairs(vim.api.nvim_tabpage_list_wins(0)) do
    widths[#widths + 1] = ("window %s: %d columns"):format(named(window), vim.api.nvim_win_get_width(window))
  end
  local autocommands = _J.autocommands_on(_J.EVERY_EVENT, with_ids)
  if not with_ids then
    for index, line in ipairs(autocommands) do
      -- The third field: "buffer N" for an autocommand local to a buffer.
      ---@param event_and_group string
      ---@param buffer string
      autocommands[index] = line:gsub("^(%S+ %S+ )buffer (%d+) ", function(event_and_group, buffer)
        return event_and_group .. "buffer " .. vim.api.nvim_buf_get_name(tonumber(buffer) --[[@as integer]]) .. " "
      end)
    end
  end
  local buffer = vim.api.nvim_win_get_buf(preview_window)
  return {
    layout = layout_named(vim.fn.winlayout()),
    widths = widths,
    buffer = with_ids and buffer or nil,
    -- `nvim_list_bufs()` includes unlisted buffers (`:help nvim_list_bufs()`).
    buffer_count = #vim.api.nvim_list_bufs(),
    name = vim.api.nvim_buf_get_name(buffer),
    filetype = vim.bo[buffer].filetype,
    listed = vim.bo[buffer].buflisted,
    modifiable = vim.bo[buffer].modifiable,
    window_options = window_option_values(preview_window, "local", {
      "wrap",
      "linebreak",
      "breakindent",
      "number",
      "relativenumber",
      "signcolumn",
      "foldcolumn",
      "foldmethod",
      "foldlevel",
      "foldenable",
      "foldtext",
      "scrollbind",
    }),
    autocommands = autocommands,
  }
end

--- Asserts, each on its own, so that two snapshots equal but wrong cannot
--- pass, that the preview's buffer in `as_laid_out` is named after the file
--- `file_buffer` holds, has the filetype `jsonl-record` and is unlisted and
--- not modifiable.
---@param as_laid_out JsonlPreviewAsLaidOut
---@param file_buffer integer
---@param moment string when, for the failure message
local function assert_preview_buffer_as_it_opens(as_laid_out, file_buffer, moment)
  assert_eq(as_laid_out.name, vim.api.nvim_buf_get_name(file_buffer) .. " [record]", moment .. " the preview's buffer name:")
  assert_eq(as_laid_out.filetype, "jsonl-record", moment .. " the preview's filetype:")
  assert_eq(as_laid_out.listed, false, moment .. " 'buflisted' of the preview's buffer:")
  assert_eq(as_laid_out.modifiable, false, moment .. " 'modifiable' of the preview's buffer:")
end

test("changing the form keeps the preview's window and buffer: before <leader>jR on the second record of the fixture file, after it and after each of nine more presses, to the trimmed form and back, the windows are the same ones in the same order with the same widths, the preview's window shows the same buffer, named after the file, with the filetype `jsonl-record`, unlisted and not modifiable, there are as many buffers, the window wraps with no line numbers and no sign column, folds by indentation and keeps every other option the preview writes in it, and the autocommands are the same ones, ids included; nothing is raised or printed", function()
  local trimmed_lines_of_record, full_lines_of_record = forms_of_the_fixture_record()
  local file_window, file_buffer, preview_window = open_file_with_preview_shown(_J.FIXTURE_FILE_RECORDS, 2)

  -- Before the presses the preview is as it opened, so that two snapshots
  -- equal but wrong cannot pass.
  local before = preview_as_laid_out(preview_window, true)
  assert_preview_beside_the_file(file_window, preview_window, "before the presses,")
  assert_preview_buffer_as_it_opens(before, file_buffer, "before the presses,")
  ---@type JsonlWindowOptionValues
  local expected_window_options = {
    wrap = true,
    linebreak = true,
    breakindent = true,
    number = false,
    relativenumber = false,
    signcolumn = "no",
    foldcolumn = "0",
    foldmethod = "indent",
    foldlevel = 20,
    foldenable = true,
    foldtext = "v:lua.require'andrew.jsonl.record_preview'.fold_text()",
    scrollbind = false,
  }
  assert_deep_eq(before.window_options, expected_window_options, "the preview window's own options before the presses:")
  forget_errors_and_messages()

  for press = 1, 10 do
    type_keys("<leader>jR")
    -- Right after the key, before the wait: a preview closed and opened
    -- again shows here, not as an invalid window in the wait.
    assert_preview_beside_the_file(file_window, preview_window, "right after press " .. press .. ",")
    wait_for_preview_lines(preview_window, press % 2 == 1 and full_lines_of_record or trimmed_lines_of_record)
    assert_deep_eq(preview_as_laid_out(preview_window, true), before, "once press " .. press .. " shows its form,")
  end
  assert_nothing_raised_or_printed()
end)

--- Waits, at most `RESULT_LIMIT_MS`, for `window` to show exactly
--- `expected`, calling `note` with the window's lines on every call of the
--- waiting condition that does not find them, the first of which comes
--- before any event is processed, so right after the caller's last key
--- (`:help vim.wait()`). Returns what `note` gave other than nil, each note
--- once while it lasts, so that a failure names each in turn. Asserts
--- nothing: the caller asserts the notes, then the lines.
---@param window integer
---@param expected string[]
---@param note fun(lines: string[]): string?
---@return string[] notes
local function notes_while_waiting_for_preview_lines(window, expected, note)
  ---@type string[]
  local notes = {}
  vim.wait(_J.RESULT_LIMIT_MS, function()
    local lines = _J.preview_lines(window)
    if _H.deep_equal(lines, expected) then
      return true
    end
    local noted = note(lines)
    if noted and notes[#notes] ~= noted then
      notes[#notes + 1] = noted
    end
    return false
  end, 10)
  return notes
end

test("with no preview open, <leader>jR in the file on the second record of the fixture file adds exactly one window, whose buffer holds no record until it holds exactly the lines the formatter gives the record's text with no limits, never the trimmed form, written once; <leader>jR again shows the trimmed form with the preview still open, <leader>jr then closes it, and <leader>jR after that opens a preview in full form again; nothing is raised or printed", function()
  local trimmed_lines_of_record, full_lines_of_record = forms_of_the_fixture_record()
  open_jsonl_file(_J.FIXTURE_FILE_RECORDS, 2)
  local windows_before = vim.api.nvim_list_wins()
  forget_errors_and_messages()

  --- Presses `<leader>jR` in the file with no preview open and asserts that
  --- the press adds exactly one window, whose buffer holds nothing but no
  --- record (a new buffer's one empty line, `:help nvim_create_buf()`) or the
  --- full form on every call of the waiting condition, ends holding the
  --- full form, and is written once. Returns the preview's window.
  ---@param moment string when, for the failure messages
  ---@return integer preview_window
  local function open_in_full_form(moment)
    local preview_window = _J.open_preview_in_full_form()
    assert_eq(#vim.api.nvim_list_wins(), #windows_before + 1, moment .. " window count:")
    -- Results are written only inside `vim.wait()` (`:help vim.schedule()`):
    -- this is the change count from before any write.
    local preview_buffer = vim.api.nvim_win_get_buf(preview_window)
    local change_count = vim.api.nvim_buf_get_changedtick(preview_buffer)
    -- What the buffer held when it was neither no record nor the full form,
    -- so that the failure names the trimmed form, should it show.
    ---@param lines string[]
    local other_bodies = notes_while_waiting_for_preview_lines(preview_window, full_lines_of_record, function(lines)
      if _H.deep_equal(lines, { "" }) then
        return nil
      end
      return ("%d lines, the trimmed form: %s"):format(#lines, tostring(_H.deep_equal(lines, trimmed_lines_of_record)))
    end)
    assert_deep_eq(other_bodies, {}, moment .. " bodies other than no record and the full form:")
    assert_deep_eq(_J.preview_lines(preview_window), full_lines_of_record, moment .. " preview lines:")
    -- One write: two written within one interval of the wait are not seen
    -- by its condition, but each raises the change count.
    assert_eq(vim.api.nvim_buf_get_changedtick(preview_buffer), change_count + 1, moment .. " the preview's change count:")
    return preview_window
  end

  local preview_window = open_in_full_form("opened by <leader>jR,")
  type_keys("<leader>jR")
  _H.assert_true(vim.api.nvim_win_is_valid(preview_window), "the preview is open after <leader>jR again")
  wait_for_preview_lines(preview_window, trimmed_lines_of_record)

  close_the_preview(preview_window, "<leader>jr in the file", "after <leader>jr,")
  assert_deep_eq(vim.api.nvim_list_wins(), windows_before, "windows after <leader>jr:")

  open_in_full_form("opened again by <leader>jR,")
  assert_nothing_raised_or_printed()
end)

--- Moves the cursor in the file's window from record 2 of the fixture file
--- onto record 1 with `k` and waits for the preview in `preview_window` to
--- show it. Record 1 has nothing to trim, which this asserts first, so the
--- move shows that the preview follows the cursor whichever form the record
--- it moves to is shown in.
---@param preview_window integer
---@param moment string when, for the failure message
local function follow_k_onto_the_fixture_files_first_record(preview_window, moment)
  local first_record = _J.FIXTURE_FILE_RECORDS[1]
  _H.assert_true(_H.deep_equal(full_lines(first_record), formatted_lines(first_record)), "record 1's two forms are the same lines")
  move_in_the_file("k")
  wait_for_preview_lines(preview_window, formatted_lines(first_record), nil, moment .. " after k,")
end

test("a preview opened by <leader>jR is the preview <leader>jr opens: with no preview open, <leader>jR in the file on the second record of the fixture file opens the preview directly to the right of the file's window, focus staying in the file's window on the same record and column in Normal mode, right after the key and once the full form has arrived; its buffer is named after the file, with the filetype `jsonl-record`, unlisted and not modifiable, and with the same windows, widths, buffers, window options and autocommands, each named rather than numbered, it is the preview <leader>jr opened there and closed; it follows a move to another record, q in it closes it and wipes its buffer, and opened again it closes, its buffer wiped, once another file is opened in the file's window and once the file's window is closed; nothing is raised or printed", function()
  local trimmed_lines_of_record, full_lines_of_record = forms_of_the_fixture_record()
  local file_window = open_jsonl_file(_J.FIXTURE_FILE_RECORDS, 2)
  local file_buffer = vim.api.nvim_win_get_buf(file_window)
  put_the_cursor_in_column_5_of_record_2(file_window)

  -- The preview <leader>jr opens on the same record of the same file, closed
  -- again before <leader>jR, so that the two are two previews. Compared
  -- without ids, which differ between any two windows or buffers
  -- (`:help window-ID`, `:help buffer-reuse`).
  local opened_by_toggle = open_preview()
  wait_for_preview_lines(opened_by_toggle, trimmed_lines_of_record)
  local as_toggle_opens_it = preview_as_laid_out(opened_by_toggle, false)
  close_the_preview(opened_by_toggle, "<leader>jr in the file", "the preview <leader>jr opened, before <leader>jR,")
  forget_errors_and_messages()

  local preview_window = _J.open_preview_in_full_form()
  -- Right after the key, before the wait, in which results are written.
  assert_preview_beside_the_file(file_window, preview_window, "right after <leader>jR,")
  wait_for_preview_lines_with_focus_in_the_file(
    file_window,
    file_buffer,
    preview_window,
    { 2, 5 },
    full_lines_of_record,
    "after <leader>jR,"
  )
  local preview_buffer = vim.api.nvim_win_get_buf(preview_window)
  local as_full_record_key_opens_it = preview_as_laid_out(preview_window, false)
  assert_preview_buffer_as_it_opens(as_full_record_key_opens_it, file_buffer, "opened by <leader>jR,")
  assert_deep_eq(as_full_record_key_opens_it, as_toggle_opens_it, "the preview opened by <leader>jR against the one <leader>jr opened:")

  follow_k_onto_the_fixture_files_first_record(preview_window, "opened by <leader>jR,")

  close_the_preview(preview_window, "q in the preview", "opened by <leader>jR, after q in it,")
  assert_eq(vim.fn.bufexists(preview_buffer), 0, "the preview's buffer exists after q:")

  vim.api.nvim_win_set_cursor(file_window, { 2, 0 })
  preview_window = _J.open_preview_in_full_form()
  wait_for_preview_lines(preview_window, full_lines_of_record)
  preview_buffer = vim.api.nvim_win_get_buf(preview_window)
  edit_another_file()
  wait_for_the_preview_to_close(preview_window, "once another file is opened in the file's window,")
  assert_eq(vim.fn.bufexists(preview_buffer), 0, "the preview's buffer exists once another file is opened in the file's window:")

  vim.cmd.buffer(file_buffer)
  vim.api.nvim_win_set_cursor(file_window, { 2, 0 })
  preview_window = _J.open_preview_in_full_form()
  wait_for_preview_lines(preview_window, full_lines_of_record)
  preview_buffer = vim.api.nvim_win_get_buf(preview_window)
  local other_window = close_the_files_window(file_window)
  wait_for_the_preview_to_close(preview_window, "once the file's window is closed,")
  assert_eq(vim.fn.bufexists(preview_buffer), 0, "the preview's buffer exists once the file's window is closed:")
  assert_deep_eq(vim.fn.winlayout(), { "leaf", other_window }, "layout once the file's window is closed:")
  assert_nothing_raised_or_printed()
end)

test("after the preview is closed by hand, with :close or <C-w>c in its window, :only in the file's window or its buffer wiped out, the first <leader>jR in the file opens a preview directly to the right of the file's window showing the record under the cursor in full form, also when typed before the close's teardown has finished; focus stays in the file's window, that preview follows the cursor, and nothing is raised or printed", function()
  local _, full_lines_of_record = forms_of_the_fixture_record()
  for _, route in ipairs(ways_to_close_by_hand) do
    for _, typed_ahead in ipairs({ true, false }) do
      ---@type string
      local moment = ("after %s, <leader>jR %s,"):format(
        route,
        typed_ahead and "typed ahead" or "once the close's teardown has finished"
      )
      local file_window, file_buffer, preview_window = open_file_with_preview_shown(_J.FIXTURE_FILE_RECORDS, 2)
      forget_errors_and_messages()
      close_the_preview_before_the_next_key(preview_window, route, typed_ahead, moment)
      put_the_cursor_in_column_5_of_record_2(file_window)

      local reopened_preview_window = _J.open_preview_in_full_form()
      -- Right after the key, before the wait, in which results are written.
      assert_preview_beside_the_file(file_window, reopened_preview_window, moment .. " right after the key,")
      wait_for_preview_lines_with_focus_in_the_file(
        file_window,
        file_buffer,
        reopened_preview_window,
        { 2, 5 },
        full_lines_of_record,
        moment
      )
      assert_preview_beside_the_file(file_window, reopened_preview_window, moment .. " once the full form has arrived,")

      follow_k_onto_the_fixture_files_first_record(reopened_preview_window, moment)
      assert_preview_beside_the_file(file_window, reopened_preview_window, moment .. " after k,")
      assert_nothing_raised_or_printed()
    end
  end
end)

test("with the second record of the fixture file, 2,664 bytes, shown in full form after <leader>jR in the file, the title is exactly `record 2 of 3 · 3 KB · full`: `full` its last part, after the size, with no `trimmed in` part, and the number, the count and the size those of the title before the key, `record 2 of 3 · 3 KB · trimmed in 2 places`; nothing is raised or printed", function()
  local _, full_lines_of_record = forms_of_the_fixture_record()
  assert_eq(#_J.FIXTURE_FILE_RECORDS[2], 2664, "bytes of the fixture record:")
  local _, _, preview_window = open_file_with_preview_shown(_J.FIXTURE_FILE_RECORDS, 2)
  assert_deep_eq(
    title_parts(preview_window),
    { "record 2 of 3", "3 KB", "trimmed in 2 places" },
    "before the key, title parts:"
  )
  forget_errors_and_messages()

  _J.press_full_record_key_and_wait_for(preview_window, full_lines_of_record)

  assert_eq(title_in_winbar(preview_window), "record 2 of 3 · 3 KB · full", "in full form, title:")
  assert_nothing_raised_or_printed()
end)

test("with the second record of the fixture file shown in full form after <leader>jR in the file, <leader>jR again gives back the trimmed form's title, exactly `record 2 of 3 · 3 KB · trimmed in 2 places`: the title the preview had before the first press, with no `full` and the count of trimmed places the formatter returned with the trimmed lines; nothing is raised or printed", function()
  local trimmed_lines_of_record, full_lines_of_record = forms_of_the_fixture_record()
  local _, _, preview_window = open_file_with_preview_shown(_J.FIXTURE_FILE_RECORDS, 2)
  local title_before = title_in_winbar(preview_window)
  assert_eq(title_before, "record 2 of 3 · 3 KB · trimmed in 2 places", "before the first press, title:")
  forget_errors_and_messages()
  _J.press_full_record_key_and_wait_for(preview_window, full_lines_of_record)

  _J.press_full_record_key_and_wait_for(preview_window, trimmed_lines_of_record)

  assert_eq(title_in_winbar(preview_window), title_before, "after the second press, title:")
  assert_nothing_raised_or_printed()
end)

test("with no preview open, <leader>jR in the file on the second record of the fixture file, 2,664 bytes, opens a preview whose first title is the full form's: no title says `trimmed` right after the key or on any call of the waiting condition before the full form arrives, and once it has the title is exactly `record 2 of 3 · 3 KB · full`; <leader>jR again gives exactly `record 2 of 3 · 3 KB · trimmed in 2 places`; nothing is raised or printed", function()
  local trimmed_lines_of_record, full_lines_of_record = forms_of_the_fixture_record()
  assert_eq(#_J.FIXTURE_FILE_RECORDS[2], 2664, "bytes of the fixture record:")
  open_jsonl_file(_J.FIXTURE_FILE_RECORDS, 2)
  forget_errors_and_messages()
  local preview_window = _J.open_preview_in_full_form()
  local trimmed_titles = notes_while_waiting_for_preview_lines(preview_window, full_lines_of_record, function()
    local title = title_in_winbar(preview_window)
    return title:find("trimmed", 1, true) and title or nil
  end)
  assert_deep_eq(trimmed_titles, {}, "before the full form arrived, titles saying `trimmed`:")
  assert_deep_eq(_J.preview_lines(preview_window), full_lines_of_record, "opened by <leader>jR, preview lines:")
  assert_eq(title_in_winbar(preview_window), "record 2 of 3 · 3 KB · full", "once the full form has arrived, title:")

  _J.press_full_record_key_and_wait_for(preview_window, trimmed_lines_of_record)

  assert_eq(title_in_winbar(preview_window), "record 2 of 3 · 3 KB · trimmed in 2 places", "after <leader>jR again, title:")
  assert_nothing_raised_or_printed()
end)

test("the size in the title is that of the record's text, the same in both forms and directly after the count: a record of 3,000 bytes trimmed in 1 place has `record 2 of 2 · 3 KB · trimmed in 1 place` and after <leader>jR in the file `record 2 of 2 · 3 KB · full`, although the full form's lines hold 10,488 bytes, and a record of about 3.9 MB trimmed to three lines has `record 2 of 2 · 3.9 MB` in both forms; nothing is raised or printed", function()
  local record_of_3_000_bytes = '{"id":[' .. ("1,"):rep(1495) .. '1]}'
  assert_eq(#record_of_3_000_bytes, 3000, "bytes of the record of 3,000 bytes:")
  assert_eq(trimmed_places(record_of_3_000_bytes), 1, "places trimmed in the record of 3,000 bytes:")
  ---@type { record: string, size: string, bytes_of_full_form: integer }[]
  local records = {
    { record = record_of_3_000_bytes, size = "3 KB", bytes_of_full_form = 10488 },
    { record = record_of_3_9_megabytes_trimmed_to_three_lines(), size = "3.9 MB", bytes_of_full_form = 4089451 },
  }
  for _, expected in ipairs(records) do
    local moment = ("on a record of %d bytes,"):format(#expected.record)
    local full_lines_of_record = full_lines(expected.record)
    local _, _, preview_window = open_file_with_preview_shown({ '{"id":1}', expected.record }, 2)
    assert_eq(
      title_in_winbar(preview_window),
      "record 2 of 2 · " .. expected.size .. " · trimmed in 1 place",
      moment .. " in the trimmed form, title:"
    )
    forget_errors_and_messages()

    _J.press_full_record_key_and_wait_for(preview_window, full_lines_of_record)

    assert_eq(
      #table.concat(_J.preview_lines(preview_window), "\n"),
      expected.bytes_of_full_form,
      moment .. " bytes of the full form's lines:"
    )
    assert_eq(
      title_in_winbar(preview_window),
      "record 2 of 2 · " .. expected.size .. " · full",
      moment .. " in the full form, title:"
    )
    assert_nothing_raised_or_printed()
  end
end)

test("in a child Neovim with a terminal UI of its own, on a record of 3.9 MB whose trimmed form is 23 lines and whose full form is 339,311, <leader>jR typed into that UI's terminal and nothing after it shows the full form with no prompt: the child stays in Normal mode, never waiting for a key, until its preview holds as many lines as the formatter gives the record's text with no limits, the last of them `]`, which closes the record; its command line, last error message and message history stay empty", function()
  local record = record_of_3_9_megabytes_long_to_prepare_in_full_form()
  assert_eq(#formatted_lines(record), 23, "lines of the record's trimmed form:")
  local full_lines_of_record = full_lines(record)
  assert_eq(#full_lines_of_record, 339311, "lines of the record's full form:")
  assert_eq(full_lines_of_record[#full_lines_of_record], "]", "last line of the record's full form:")

  -- The child has a terminal UI of its own, in a pseudo terminal (`:help
  -- jobstart()`, `pty`), and this Neovim talks to it over the address it
  -- listens on (`:help --listen`).
  local child_script = [[
local _J = dofile(os.getenv("JSONL_FIXTURES"))
local records_path = os.getenv("JSONL_RECORDS")
_J.open_jsonl_file(vim.fn.readfile(records_path), 2, records_path)
local preview_window = _J.open_preview()
if vim.wait(2 * _J.RESULT_LIMIT_MS, function()
  return _J.has_winbar(preview_window)
end, 10) then
  vim.g.jsonl_preview_buffer = vim.api.nvim_win_get_buf(preview_window)
end
]]
  local directory, script, env = write_child_neovim_files(child_script, { '{"id":1}', record })
  env.TERM = "xterm-256color"
  local address = directory .. "/child.sock"
  local job = vim.fn.jobstart({ vim.v.progpath, "-u", "NONE", "-i", "NONE", "-n", "--listen", address, "-S", script }, {
    pty = true,
    width = 80,
    height = 24,
    env = env,
    -- The terminal UI's output is read and dropped, so that it never waits
    -- on a full pseudo terminal.
    on_stdout = function() end,
  })
  _H.assert_true(job > 0, "the child Neovim started, job " .. job .. ":")

  -- The terminal UI starts the editor as a server, its own child process
  -- (`:help startup-tui`); both are ended when the case ends, and at
  -- `child_limit_ms` after the child listens, more than the case's own waits
  -- after that. A request other than its mode waits while the child waits
  -- for a key (see `ask`), and `vim.rpcrequest()` has no time limit of its
  -- own on 0.12: ending the child is what makes such a request fail instead
  -- of hanging the spec. The watchdog is a `vim.uv` timer, which runs while
  -- this Neovim waits on a request, and so calls no `vim.api` function
  -- (`:help lua-loop-callbacks`).
  ---@type integer[]
  local child_processes = {}
  local is_ended_at_the_limit = false
  local child_limit_ms = 5 * _J.RESULT_LIMIT_MS
  local watchdog = assert(vim.uv.new_timer())

  local is_done, failure = pcall(function()
    _H.assert_true(
      vim.wait(_J.RESULT_LIMIT_MS, function()
        return vim.uv.fs_stat(address) ~= nil
      end, 10),
      "the child Neovim listens on " .. address .. ":"
    )
    local servers = vim.api.nvim_get_proc_children(vim.fn.jobpid(job))
    assert_eq(#servers, 1, "editor servers of the child's terminal UI:")
    child_processes = { servers[1], vim.fn.jobpid(job) }
    watchdog:start(child_limit_ms, 0, function()
      is_ended_at_the_limit = true
      for _, process in ipairs(child_processes) do
        vim.uv.kill(process, "sigkill")
      end
    end)
    local channel = vim.fn.sockconnect("pipe", address, { rpc = true }) --[[@as integer]]
    --- Asks the child `method` with `...`, unless it waits for a key, when
    --- a request that is not fast would wait for that key too. Its mode is a
    --- fast request, answered even then (`:help api-fast`).
    ---@param method string
    ---@param ... any
    ---@return any
    local function ask(method, ...)
      local mode = vim.rpcrequest(channel, "nvim_get_mode") --[[@as vim.api.keyset.get_mode]]
      if mode.blocking then
        error(("the child waits for a key in mode %q, so %s was not asked"):format(mode.mode, method), 0)
      end
      return vim.rpcrequest(channel, method, ...)
    end
    ---@type integer?
    local preview_buffer
    vim.wait(2 * _J.RESULT_LIMIT_MS, function()
      local buffer = ask("nvim_eval", "get(g:, 'jsonl_preview_buffer', v:null)")
      if buffer ~= vim.NIL then
        preview_buffer = buffer --[[@as integer]]
      end
      return preview_buffer ~= nil
    end, 20)
    _H.assert_true(preview_buffer ~= nil, "the child's preview showed the record:")
    ---@cast preview_buffer integer
    assert_eq(#(ask("nvim_list_uis") --[[@as table[] ]]), 1, "UIs attached to the child:")
    assert_eq(
      ask("nvim_buf_line_count", preview_buffer),
      23,
      "before the key, lines of the child's preview, the trimmed form's:"
    )
    --- The bottom row of the child's screen, where its command line is.
    ---@return string
    local function command_line_row()
      return ask(
        "nvim_exec_lua",
        "local row = {} for column = 1, vim.o.columns do row[column] = vim.fn.screenstring(vim.o.lines, column) end return table.concat(row)",
        {}
      ) --[[@as string]]
    end
    -- The file's `:edit` message stands on the command line until cleared.
    ask("nvim_command", "messages clear")
    ask("nvim_set_vvar", "errmsg", "")
    ask("nvim_command", "echo '' | redraw")
    assert_eq(command_line_row(), (" "):rep(80), "before the key, the child's command line:")

    -- Typed into the pseudo terminal the child's UI reads its keys from
    -- (`:help chansend()`); with `mapleader` unset `<leader>` is a backslash
    -- (`:help mapleader`).
    vim.fn.chansend(job, "\\jR")
    -- Its mode is asked first each time, as `ask` does; once it is not plain
    -- Normal mode, nothing else is asked.
    ---@type string[]
    local modes = {}
    local line_count = 0
    vim.wait(2 * _J.RESULT_LIMIT_MS, function()
      local mode = vim.rpcrequest(channel, "nvim_get_mode") --[[@as vim.api.keyset.get_mode]]
      local described = mode.mode .. (mode.blocking and " waiting for a key" or "")
      if modes[#modes] ~= described then
        modes[#modes + 1] = described
      end
      if described ~= "n" then
        return true
      end
      line_count = vim.rpcrequest(channel, "nvim_buf_line_count", preview_buffer) --[[@as integer]]
      return line_count == #full_lines_of_record
    end, 20)

    assert_deep_eq(modes, { "n" }, "modes of the child until the full form arrived:")
    assert_eq(line_count, 339311, "lines of the child's preview, the full form's:")
    assert_deep_eq(
      ask("nvim_buf_get_lines", preview_buffer, -2, -1, true),
      { "]" },
      "last line of the child's preview:"
    )
    assert_eq(command_line_row(), (" "):rep(80), "after the key, the child's command line:")
    assert_eq(ask("nvim_get_vvar", "errmsg"), "", "the child's last error message:")
    assert_eq(
      (ask("nvim_exec2", "messages", { output = true }) --[[@as { output: string }]]).output,
      "",
      "the child's message history:"
    )
  end)
  watchdog:stop()
  watchdog:close()
  -- An editor server waiting for a key outlives its terminal UI on 0.12.
  for _, process in ipairs(child_processes) do
    vim.uv.kill(process, "sigkill")
  end
  vim.fn.jobstop(job)
  vim.fn.delete(directory, "rf")
  if not is_done then
    if is_ended_at_the_limit then
      failure = ("the child answered no request for %d ms and was ended (a child waiting for a key answers none): %s"):format(
        child_limit_ms,
        tostring(failure)
      )
    end
    error(failure, 0)
  end
end)

--- Waits, at most `RESULT_LIMIT_MS`, for the next write into
--- `preview_buffer`, whose change count was `change_count`, and asserts that
--- it was written exactly once. For a write that may leave the lines as they
--- were: a wait on them would return before it, and a wait whose condition
--- holds at once runs no event (`:help vim.wait()`); each write raises the
--- change count by 1 (`:help b:changedtick`).
---@param preview_buffer integer
---@param change_count integer
---@param moment string when, for the failure message
local function wait_for_one_write(preview_buffer, change_count, moment)
  vim.wait(_J.RESULT_LIMIT_MS, function()
    return vim.api.nvim_buf_get_changedtick(preview_buffer) > change_count
  end, 10)
  assert_eq(vim.api.nvim_buf_get_changedtick(preview_buffer), change_count + 1, moment .. " the preview's change count:")
end

--- A note of what the preview in `preview_window` shows, for its `lines`:
--- which form of a record they are, `trimmed_lines_of_record` or
--- `full_lines_of_record`, or how many other lines, and the title above
--- them, e.g. "the trimmed form under `record 2 of 2 · 575 KB · trimmed in 1
--- place`". It names the form without printing lines too many for a failure
--- message.
---@param preview_window integer
---@param trimmed_lines_of_record string[]
---@param full_lines_of_record string[]
---@return fun(lines: string[]): string body_and_title
local function body_and_title_in(preview_window, trimmed_lines_of_record, full_lines_of_record)
  --- Which form the preview's body is, and the title above it.
  ---@param lines string[] the preview's lines
  ---@return string
  return function(lines)
    local body = _H.deep_equal(lines, trimmed_lines_of_record) and "the trimmed form"
      or _H.deep_equal(lines, full_lines_of_record) and "the full form"
      or ("%d other lines"):format(#lines)
    return ("%s under `%s`"):format(body, title_in_winbar(preview_window))
  end
end

test("on a record whose full form takes long to prepare, the title names a form only once the body shows it: right after <leader>jR in the file and on every call of the waiting condition until the full form arrives the body is the trimmed form under `record 2 of 2 · 575 KB · trimmed in 1 place`, and the call that finds the full lines finds `record 2 of 2 · 575 KB · full`; <leader>jR again does the same the other way; nothing is raised or printed", function()
  local record = _J.record_slow_to_format_in_full_form_only()
  local trimmed_lines_of_record, full_lines_of_record = formatted_lines(record), full_lines(record)
  assert_eq(trimmed_places(record), 1, "places trimmed in the record:")
  assert_eq(#full_lines_of_record, 100000, "lines of the full form:")
  local trimmed_title, full_title = "record 2 of 2 · 575 KB · trimmed in 1 place", "record 2 of 2 · 575 KB · full"
  local _, _, preview_window = open_file_with_preview_shown({ '{"id":1}', record }, 2)
  assert_eq(title_in_winbar(preview_window), trimmed_title, "before the key, title:")
  forget_errors_and_messages()

  local body_and_title = body_and_title_in(preview_window, trimmed_lines_of_record, full_lines_of_record)
  --- Presses <leader>jR in the file and asserts that every call of the
  --- waiting condition before `expected` arrives, the first of which runs
  --- right after the key, before any event is processed (`:help vim.wait()`),
  --- sees `shown_before` and nothing else, and that the call that finds
  --- `expected` sees `title_once_shown`: `vim.wait()` returns on that call
  --- with nothing run after it, nor in `wait_for_many_preview_lines`, whose
  --- condition holds on its first, immediate call, so the title read next is
  --- the one it saw.
  ---@param expected string[] the form the press asks for
  ---@param shown_before string the body and title until it arrives
  ---@param title_once_shown string
  ---@param moment string when, for the failure message
  local function press_and_watch(expected, shown_before, title_once_shown, moment)
    type_keys("<leader>jR")
    local notes = notes_while_waiting_for_preview_lines(preview_window, expected, body_and_title)
    assert_deep_eq(notes, { shown_before }, moment .. " until the form arrived:")
    wait_for_many_preview_lines(preview_window, expected)
    assert_eq(title_in_winbar(preview_window), title_once_shown, moment .. " on the call that found the lines, title:")
  end

  press_and_watch(full_lines_of_record, "the trimmed form under `" .. trimmed_title .. "`", full_title, "to the full form,")
  press_and_watch(trimmed_lines_of_record, "the full form under `" .. full_title .. "`", trimmed_title, "back to the trimmed form,")
  assert_nothing_raised_or_printed()
end)

test("on a record with nothing to trim, no array of more than 20 items and no string of more than 2,000 characters, <leader>jR in the file writes the preview once and leaves exactly the lines it held, the formatter's with its default limits, which are its lines with no limits, under a title that ends in `· full`; before the press and after a second press, which writes the same lines again once, the title ends with the size; so it is for record 1 of the fixture file, a record whose array and string are exactly at the formatter's default limits, and the records of one scalar `42`, `\"text\"` and `null`; nothing is raised or printed on any press", function()
  ---@type { records: string[], cursor_record: integer, title: string }[]
  local files = {
    { records = _J.FIXTURE_FILE_RECORDS, cursor_record = 1, title = "record 1 of 3 · 8 B" },
    { records = { '{"id":1}', record_at_the_limits() }, cursor_record = 2, title = "record 2 of 2 · 2 KB" },
    { records = { '{"id":1}', "42" }, cursor_record = 2, title = "record 2 of 2 · 2 B" },
    { records = { '{"id":1}', '"text"' }, cursor_record = 2, title = "record 2 of 2 · 6 B" },
    { records = { '{"id":1}', "null" }, cursor_record = 2, title = "record 2 of 2 · 4 B" },
  }
  for _, file in ipairs(files) do
    local record = file.records[file.cursor_record]
    local moment = ("on %s,"):format(#record > 20 and ("a record of %d bytes"):format(#record) or record)
    assert_eq(trimmed_places(record), 0, moment .. " places trimmed:")
    assert_deep_eq(full_lines(record), formatted_lines(record), moment .. " the formatter's lines with no limits:")
    local _, _, preview_window = open_file_with_preview_shown(file.records, file.cursor_record)
    local preview_buffer = vim.api.nvim_win_get_buf(preview_window)
    local lines_before = _J.preview_lines(preview_window)
    assert_eq(title_in_winbar(preview_window), file.title, moment .. " before the press, title:")
    forget_errors_and_messages()

    --- Presses <leader>jR in the file and waits for the one write it makes
    --- (`wait_for_one_write`), which leaves the lines as they were.
    ---@param expected_title string
    ---@param press string which press, for the failure messages
    local function press_and_wait_for_its_write(expected_title, press)
      local change_count = vim.api.nvim_buf_get_changedtick(preview_buffer)
      type_keys("<leader>jR")
      local after = moment .. " after the " .. press .. ","
      wait_for_one_write(preview_buffer, change_count, after)
      assert_deep_eq(_J.preview_lines(preview_window), lines_before, after .. " preview lines:")
      assert_eq(title_in_winbar(preview_window), expected_title, after .. " title:")
      assert_nothing_raised_or_printed()
    end

    press_and_wait_for_its_write(file.title .. " · full", "first press")
    press_and_wait_for_its_write(file.title, "second press")
  end
end)

--- Moves in the file with `keys`, sending `CursorMoved`, and asserts with
--- `assert_one_request_shows` that the move shows exactly
--- `trimmed_lines_of_record` under exactly `title`, starting exactly one
--- formatting request.
---@param preview_window integer
---@param keys string
---@param trimmed_lines_of_record string[]
---@param title string
---@param moment string when, for the failure message
local function move_and_wait_for_the_trimmed_form(preview_window, keys, trimmed_lines_of_record, title, moment)
  assert_one_request_shows(preview_window, function()
    move_in_the_file(keys)
  end, trimmed_lines_of_record, title, moment)
end

test("with the second record of the fixture file shown in full form, a move to its third record with CursorMoved shows that record exactly as the formatter formats it with its default limits, its long array's trim marker included, under exactly `record 3 of 3 · 111 B · trimmed in 1 place`, and starts exactly one formatting request; so does a move up with k from the third record shown in full form onto the second, and a jump with G from a second record shown in full form over 197 records onto a last record holding the third's text; one <leader>jR then shows the record moved to in full form; nothing is raised or printed", function()
  local many_records = records_of_ids(200)
  many_records[2] = _J.FIXTURE_FILE_RECORDS[2]
  many_records[200] = _J.FIXTURE_FILE_RECORDS[3]
  ---@type { records: string[], from: integer, keys: string, to: integer, title: string, marker: string }[]
  local moves = {
    {
      records = _J.FIXTURE_FILE_RECORDS,
      from = 2,
      keys = "j",
      to = 3,
      title = "record 3 of 3 · 111 B · trimmed in 1 place",
      marker = "    … 5 more items",
    },
    {
      records = _J.FIXTURE_FILE_RECORDS,
      from = 3,
      keys = "k",
      to = 2,
      title = "record 2 of 3 · 3 KB · trimmed in 2 places",
      marker = "    … 10 more items",
    },
    {
      records = many_records,
      from = 2,
      keys = "G",
      to = 200,
      title = "record 200 of 200 · 111 B · trimmed in 1 place",
      marker = "    … 5 more items",
    },
  }
  for _, move in ipairs(moves) do
    local record_moved_to = move.records[move.to]
    local moment = ("after %s from record %d in full form,"):format(move.keys, move.from)
    local trimmed_lines_of_record, full_lines_of_record =
      differing_forms_of(record_moved_to, moment .. " the two forms of the record moved to differ")
    _H.assert_true(
      vim.tbl_contains(trimmed_lines_of_record, move.marker),
      moment .. " the trimmed form of the record moved to holds `" .. move.marker .. "`"
    )
    local _, _, preview_window = open_file_with_preview_shown(move.records, move.from)
    forget_errors_and_messages()
    _J.press_full_record_key_and_wait_for(preview_window, full_lines(move.records[move.from]))
    move_and_wait_for_the_trimmed_form(preview_window, move.keys, trimmed_lines_of_record, move.title, moment)

    _J.press_full_record_key_and_wait_for(preview_window, full_lines_of_record)
    assert_nothing_raised_or_printed()
  end
end)

test("with the second record of the fixture file shown in full form, a move to its third record and a move back, each with CursorMoved, show the second record exactly as the formatter formats it with its default limits, under exactly `record 2 of 3 · 3 KB · trimmed in 2 places`, with no `· full`, each move starting exactly one formatting request; one <leader>jR then shows it in full form again, and left and returned to a second time it is trimmed again; nothing is raised or printed", function()
  local trimmed_lines_of_record, full_lines_of_record = forms_of_the_fixture_record()
  local trimmed_lines_of_third_record = formatted_lines(_J.FIXTURE_FILE_RECORDS[3])
  local _, _, preview_window = open_file_with_preview_shown(_J.FIXTURE_FILE_RECORDS, 2)
  forget_errors_and_messages()
  for _, time in ipairs({ "first", "second" }) do
    local moment = ("shown in full form and left a %s time,"):format(time)
    _J.press_full_record_key_and_wait_for(preview_window, full_lines_of_record)
    move_and_wait_for_the_trimmed_form(
      preview_window,
      "j",
      trimmed_lines_of_third_record,
      "record 3 of 3 · 111 B · trimmed in 1 place",
      moment .. " after j,"
    )
    move_and_wait_for_the_trimmed_form(
      preview_window,
      "k",
      trimmed_lines_of_record,
      "record 2 of 3 · 3 KB · trimmed in 2 places",
      moment .. " after k back,"
    )
  end
  assert_nothing_raised_or_printed()
end)

test("with the fixture file's second record shown trimmed, and again shown in full form, a move to its third record and <leader>jR typed together in the file, with no CursorMoved sent between them, show the third record in full form, exactly the formatter's lines with no limits, under exactly `record 3 of 3 · 111 B · full`, and start exactly one formatting request; a CursorMoved sent afterwards starts no request and leaves the preview's lines, change count and title as they were; nothing is raised or printed", function()
  local _, full_lines_of_third_record =
    differing_forms_of(_J.FIXTURE_FILE_RECORDS[3], "the two forms of the third record differ")
  local _, full_lines_of_record = forms_of_the_fixture_record()
  ---@type { form: string, is_full: boolean }[]
  local starts = { { form = "trimmed", is_full = false }, { form = "in full form", is_full = true } }
  for _, start in ipairs(starts) do
    local moment = ("with the second record shown %s, after j<leader>jR,"):format(start.form)
    local file_window, _, preview_window = open_file_with_preview_shown(_J.FIXTURE_FILE_RECORDS, 2)
    forget_errors_and_messages()
    if start.is_full then
      _J.press_full_record_key_and_wait_for(preview_window, full_lines_of_record)
    end
    assert_one_request_shows(preview_window, function()
      -- The move and the key are typed together and no `CursorMoved` is
      -- sent between them, as typeahead may leave it unsent (`:help
      -- CursorMoved`: "Not always triggered when there is typeahead"): the
      -- preview still shows the second record when the key runs. A follow
      -- onto the third record in between would start a second request.
      type_keys("j<leader>jR")
    end, full_lines_of_third_record, "record 3 of 3 · 111 B · full", moment)
    assert_eq(vim.api.nvim_win_get_cursor(file_window)[1], 3, moment .. " the file's cursor on record:")

    local as_shown = preview_as_shown(preview_window)
    local after_the_event = _J.count_worker_requests_during(function()
      vim.api.nvim_exec_autocmds("CursorMoved", {})
      _J.run_scheduled_callbacks()
    end)
    _J.wait_for_every_request_to_return(after_the_event)
    local later = moment .. " then CursorMoved,"
    assert_eq(after_the_event.started, 0, later .. " formatting requests started:")
    assert_preview_as_it_was(preview_window, as_shown, later)
    assert_nothing_raised_or_printed()
  end
end)

---@class JsonlWayToOpenAFullPreview
---@field how string how the preview was opened, for the failure message
---@field is_opened_by_full_record_key boolean opened by `<leader>jR`, rather than by `<leader>jr` and then given `<leader>jR`
---@field open fun(): integer presses the key that opens the preview and returns its window

--- The two ways a preview comes to show the fixture record in full form.
---@type JsonlWayToOpenAFullPreview[]
local ways_to_open_a_full_preview = {
  { how = "opened by <leader>jr, then given <leader>jR", is_opened_by_full_record_key = false, open = open_preview },
  { how = "opened by <leader>jR", is_opened_by_full_record_key = true, open = _J.open_preview_in_full_form },
}

--- Opens the fixture file as the only window with its cursor in column 5 of
--- record 2, opens the preview the way `opening` says and waits for it to
--- show the fixture record in full form, exactly the formatter's lines with
--- no limits.
---@param opening JsonlWayToOpenAFullPreview
---@param moment string when, for the failure message
---@return integer file_window
---@return integer file_buffer
---@return integer preview_window
local function open_the_fixture_file_showing_its_record_in_full_form(opening, moment)
  local file_window = open_jsonl_file(_J.FIXTURE_FILE_RECORDS, 2)
  local file_buffer = vim.api.nvim_win_get_buf(file_window)
  put_the_cursor_in_column_5_of_record_2(file_window)
  local trimmed_lines_of_record, full_lines_of_record = forms_of_the_fixture_record()
  local preview_window = opening.open()
  if opening.is_opened_by_full_record_key then
    wait_for_preview_lines(preview_window, full_lines_of_record, nil, moment)
  else
    wait_for_preview_lines(preview_window, trimmed_lines_of_record, nil, moment)
    _J.press_full_record_key_and_wait_for(preview_window, full_lines_of_record)
  end
  return file_window, file_buffer, preview_window
end

--- Runs `close`, a key that closes the preview, and asserts that it starts
--- no formatting request and that, right after it and once every scheduled
--- callback has run, the windows are laid out as `layout` and focus is in
--- the file's window with the cursor in column 5 of record 2, in Normal mode.
---@param close fun()
---@param layout table the layout expected, as `vim.fn.winlayout()` gives it
---@param file_window integer
---@param file_buffer integer
---@param moment string when, for the failure message
local function assert_closed_starting_no_request(close, layout, file_window, file_buffer, moment)
  local requests = _J.count_worker_requests_during(function()
    close()
    -- Right after the key, before any wait, in which results are written.
    assert_deep_eq(vim.fn.winlayout(), layout, moment .. " right after the key, layout:")
    assert_focus_in_the_file(file_window, file_buffer, { 2, 5 }, moment .. " right after the key,")
    _J.run_scheduled_callbacks()
  end)
  -- A request the key started would return only later: wait for it, so
  -- that what it writes shows below.
  _J.wait_for_every_request_to_return(requests)
  assert_eq(requests.started, 0, moment .. " formatting requests started by the key:")
  assert_deep_eq(vim.fn.winlayout(), layout, moment .. " once every scheduled callback has run, layout:")
  assert_focus_in_the_file(file_window, file_buffer, { 2, 5 }, moment .. " once every scheduled callback has run,")
end

test("with the second record of the fixture file shown in full form, in a preview <leader>jr opened and in one <leader>jR opened, <leader>jr in the file closes the preview and starts no formatting request: the windows are the ones from before the preview opened, and focus is in the file's window on the same record and column, in Normal mode, right after the key and once every scheduled callback has run; a move to another record afterwards opens no window; nothing is raised or printed", function()
  for _, opening in ipairs(ways_to_open_a_full_preview) do
    local moment = ("<leader>jr in the file, in a preview %s,"):format(opening.how)
    local file_window, file_buffer, preview_window = open_the_fixture_file_showing_its_record_in_full_form(opening, moment)
    -- The windows from before the preview opened: the file's, the only one.
    local layout_before = { "leaf", file_window }
    forget_errors_and_messages()

    assert_closed_starting_no_request(function()
      close_the_preview(preview_window, "<leader>jr in the file", moment .. " right after the key,")
    end, layout_before, file_window, file_buffer, moment)

    move_in_the_file("j")
    -- Lets whatever the move scheduled run before the windows are read.
    _J.run_scheduled_callbacks()
    -- The cursor did move: an unchanged layout after no move would show nothing.
    assert_deep_eq(vim.api.nvim_win_get_cursor(file_window), { 3, 5 }, moment .. " after j, cursor in the file:")
    assert_deep_eq(vim.fn.winlayout(), layout_before, moment .. " after j, layout:")
    assert_nothing_raised_or_printed()
  end
end)

test("with the second record of the fixture file shown in full form, in a preview <leader>jr opened and in one <leader>jR opened, with another window below the preview, q and <leader>jr typed in the preview's window each close the preview, open no window and start no formatting request: the windows left are the file's and the one below it, and focus is in the file's window on the same record and column, in Normal mode, right after the key and once every scheduled callback has run; nothing is raised or printed", function()
  for _, opening in ipairs(ways_to_open_a_full_preview) do
    for _, key in ipairs({ "q", "<leader>jr" }) do
      local moment = ("%s in a preview %s,"):format(key, opening.how)
      local file_window, file_buffer, preview_window = open_the_fixture_file_showing_its_record_in_full_form(opening, moment)
      local window_below = open_a_window_below_the_preview(preview_window)
      enter_the_preview(preview_window)
      forget_errors_and_messages()

      assert_closed_starting_no_request(function()
        type_keys(key)
      end, { "row", { { "leaf", file_window }, { "leaf", window_below } } }, file_window, file_buffer, moment)
      assert_nothing_raised_or_printed()
    end
  end
end)

---@class JsonlOpeningAgain
---@field key string the key pressed, for the failure message
---@field open fun(): integer presses the key and returns the window it added
---@field lines string[] the lines the preview it opens shows
---@field title string the title it shows them under

test("a preview opened again after one showing a record in full form knows nothing of it: with the second record of the fixture file shown in full form, in a preview <leader>jr opened and in one <leader>jR opened, closed with <leader>jr in the file, q in its window or :close there, also with the next key typed before the close's teardown has finished, <leader>jr pressed again without moving shows the record exactly as the formatter formats it with its default limits under exactly `record 2 of 3 · 3 KB · trimmed in 2 places`, with no `· full`, and <leader>jR in its place shows exactly the formatter's lines with no limits under exactly `record 2 of 3 · 3 KB · full`; nothing is raised or printed", function()
  local trimmed_lines_of_record, full_lines_of_record = forms_of_the_fixture_record()
  ---@type { how: JsonlClosing, is_typed_ahead: boolean }[]
  local closings = {
    { how = "<leader>jr in the file", is_typed_ahead = false },
    { how = "q in the preview", is_typed_ahead = false },
    { how = ":close in the preview", is_typed_ahead = false },
    -- The forget after a close by hand is deferred: a key typed ahead finds
    -- the closed preview not yet forgotten.
    { how = ":close in the preview", is_typed_ahead = true },
  }
  ---@type JsonlOpeningAgain[]
  local reopenings = {
    {
      key = "<leader>jr",
      open = open_preview,
      lines = trimmed_lines_of_record,
      title = "record 2 of 3 · 3 KB · trimmed in 2 places",
    },
    {
      key = "<leader>jR",
      open = _J.open_preview_in_full_form,
      lines = full_lines_of_record,
      title = "record 2 of 3 · 3 KB · full",
    },
  }
  for _, opening in ipairs(ways_to_open_a_full_preview) do
    for _, closing in ipairs(closings) do
      for _, reopening in ipairs(reopenings) do
        local moment = ("in a preview %s, closed with %s%s, then %s,"):format(
          opening.how,
          closing.how,
          closing.is_typed_ahead and " and the next key typed ahead" or "",
          reopening.key
        )
        local file_window, _, preview_window = open_the_fixture_file_showing_its_record_in_full_form(opening, moment)
        forget_errors_and_messages()

        close_the_preview_before_the_next_key(preview_window, closing.how, closing.is_typed_ahead, moment)
        -- Without moving: the press is on the record that was shown in full.
        assert_deep_eq(vim.api.nvim_win_get_cursor(file_window), { 2, 5 }, moment .. " cursor in the file:")
        local reopened_window = reopening.open()
        wait_for_preview_lines(reopened_window, reopening.lines, nil, moment)
        assert_eq(title_in_winbar(reopened_window), reopening.title, moment .. " title:")
        assert_nothing_raised_or_printed()
      end
    end
  end
end)

test("an edited record stays in the full form: with the second record of the fixture file shown in full form, in a preview <leader>jr opened and in one <leader>jR opened, an item of 1,000 characters typed at the end of its array of 30 items, with TextChanged sent, shows exactly the formatter's lines for the edited text with no limits, the new item after all the others, under exactly `record 2 of 3 · 4 KB · full`; edited into text that is not valid JSON it shows the decoder's message under `· not valid JSON`, and edited back it is in full form again under `· full`; the same edit to the record shown trimmed shows it trimmed; nothing is raised or printed", function()
  local record = _J.FIXTURE_FILE_RECORDS[2]
  -- Long enough to change the size in the title: a short item leaves `3 KB`.
  local item = '"' .. ("y"):rep(1000) .. '"'
  -- The record's first `]` closes its array of 30 items.
  local end_of_array = assert(record:find("]", 1, true))
  local edited_record = record:sub(1, end_of_array - 1) .. "," .. item .. record:sub(end_of_array)
  local typed_edit = "0f]i," .. item .. "<Esc>"
  -- Without its closing brace, which `$x` deletes and `a}` types again.
  local invalid_record = edited_record:sub(1, -2)
  local trimmed_lines_of_edited_record, full_lines_of_edited_record =
    differing_forms_of(edited_record, "the edited record's two forms differ")
  local item_line = 0
  for index, line in ipairs(full_lines_of_edited_record) do
    if line == "    " .. item then
      item_line = index
    end
  end
  assert_deep_eq(
    { unpack(full_lines_of_edited_record, item_line - 1, item_line + 1) },
    { "    30,", "    " .. item, "  ]," },
    "the edited record's full form, around the new item:"
  )

  for _, opening in ipairs(ways_to_open_a_full_preview) do
    local moment = ("in a preview %s,"):format(opening.how)
    local _, _, preview_window = open_the_fixture_file_showing_its_record_in_full_form(opening, moment)
    moment = ("in a preview %s, after the edit,"):format(opening.how)
    forget_errors_and_messages()

    edit_in_the_file(typed_edit)
    assert_eq(vim.api.nvim_get_current_line(), edited_record, moment .. " the record in the file:")
    wait_for_preview_lines(preview_window, full_lines_of_edited_record, nil, moment)
    assert_eq(title_in_winbar(preview_window), "record 2 of 3 · 4 KB · full", moment .. " title:")

    moment = ("in a preview %s, after the edit and $x,"):format(opening.how)
    edit_in_the_file("$x")
    assert_eq(vim.api.nvim_get_current_line(), invalid_record, moment .. " the record in the file:")
    wait_for_preview_lines(preview_window, { decoder_message(invalid_record) }, nil, moment)
    assert_eq(title_in_winbar(preview_window), "record 2 of 3 · 4 KB · not valid JSON", moment .. " title:")

    moment = ("in a preview %s, after the edit, $x and a},"):format(opening.how)
    edit_in_the_file("a}<Esc>")
    assert_eq(vim.api.nvim_get_current_line(), edited_record, moment .. " the record in the file:")
    wait_for_preview_lines(preview_window, full_lines_of_edited_record, nil, moment)
    assert_eq(title_in_winbar(preview_window), "record 2 of 3 · 4 KB · full", moment .. " title:")
    assert_nothing_raised_or_printed()
  end

  local moment = "with the record shown trimmed, after the edit,"
  local _, _, preview_window = open_file_with_preview_shown(_J.FIXTURE_FILE_RECORDS, 2)
  forget_errors_and_messages()
  edit_in_the_file(typed_edit)
  assert_eq(vim.api.nvim_get_current_line(), edited_record, moment .. " the record in the file:")
  wait_for_preview_lines(preview_window, trimmed_lines_of_edited_record, nil, moment)
  assert_eq(title_in_winbar(preview_window), "record 2 of 3 · 4 KB · trimmed in 2 places", moment .. " title:")
  assert_nothing_raised_or_printed()
end)

test("the full form is valid JSON text with the record's value: with the preview on the second record of the fixture file, and on a record whose array of 25 arrays of 25 items each and whose string of 2,800 characters as written the trimmed form cuts, whose strings hold quotes, backslashes, `\\u` escapes and `[`, `{`, `,` and `:`, in a key too, and whose one other string is `… 3 more items`, the preview's lines after <leader>jR in the file, joined with newlines, decode with the built-in decoder to a value equal in depth to the decoded text of the record; the string holding `…` is shown as written and the full form holds no other `…`; the trimmed form's lines, joined the same way, do not decode to that value; nothing is raised or printed", function()
  --- Opens a JSONL file of `records` with the preview showing the second
  --- trimmed, asserts that its lines joined with newlines do not decode to
  --- the value of the record's text, presses `<leader>jR` in the file and
  --- waits for exactly `full_lines_of_record`, then asserts that those lines
  --- joined with newlines decode to the value of the record's text, and hold
  --- as many `…` as that text. Returns the preview's window.
  ---@param records string[]
  ---@param full_lines_of_record string[]
  ---@param moment string what the record is, for the failure message
  ---@return integer preview_window
  local function assert_full_form_decodes_to_the_record(records, full_lines_of_record, moment)
    local record = records[2]
    local value_of_record = vim.json.decode(record)
    -- Waits for exactly the trimmed form.
    local _, _, preview_window = open_file_with_preview_shown(records, 2)
    local is_trimmed_json, trimmed_value = pcall(vim.json.decode, table.concat(_J.preview_lines(preview_window), "\n"))
    _H.assert_false(
      is_trimmed_json and _H.deep_equal(trimmed_value, value_of_record),
      moment .. " the trimmed form's lines decode to the record's value:"
    )
    forget_errors_and_messages()

    _J.press_full_record_key_and_wait_for(preview_window, full_lines_of_record)

    local text = table.concat(_J.preview_lines(preview_window), "\n")
    local is_json, value = pcall(vim.json.decode, text)
    _H.assert_true(is_json, moment .. " the full form's lines decode: " .. tostring(value))
    assert_deep_eq(value, value_of_record, moment .. " the value of the full form's lines:")
    assert_eq(select(2, text:gsub("…", "")), select(2, record:gsub("…", "")), moment .. " `…` in the full form:")
    assert_nothing_raised_or_printed()
    return preview_window
  end

  local _, full_lines_of_record = forms_of_the_fixture_record()
  assert_full_form_decodes_to_the_record(_J.FIXTURE_FILE_RECORDS, full_lines_of_record, "on the fixture record,")

  ---@type string[]
  local arrays = {}
  for array = 1, 25 do
    arrays[array] = "[" .. table.concat(vim.fn.range(array * 100 + 1, array * 100 + 25), ",") .. "]"
  end
  local escapes = [["quote \" backslash \\ \u00e9 \u65e5 \ud83d\ude00 [ ] { } , :"]]
  local record = '{"note":"… 3 more items","arrays":['
    .. table.concat(arrays, ",")
    .. '],"escapes":'
    .. escapes
    .. [[,"key [{,:\" \\ \u00e9":]]
    .. escapes
    .. ',"long":"'
    .. ([[a\"[{,:]]):rep(400)
    .. '"}'
  -- One place for the array of arrays, one for each of the 20 arrays in it
  -- the trimmed form shows, and one for the long string.
  assert_eq(trimmed_places(record), 22, "places trimmed in the record of arrays and escapes:")
  local _, full_lines_of_record_of_arrays_and_escapes =
    differing_forms_of(record, "the two forms of the record of arrays and escapes differ")
  local preview_window = assert_full_form_decodes_to_the_record(
    { '{"id":1}', record },
    full_lines_of_record_of_arrays_and_escapes,
    "on the record of arrays and escapes,"
  )
  _H.assert_true(
    vim.tbl_contains(_J.preview_lines(preview_window), '  "note": "… 3 more items",'),
    "the string holding `…` as written among the full form's lines:"
  )
end)

test("a record renumbered by an edit above it returns to the trimmed form: with the third record of the fixture file shown in full form, the first record removed, so that the same text is record 2 under the cursor, or a record added above it, making it record 4, with TextChanged and CursorMoved sent in either order, shows the record exactly as the formatter formats it with its default limits under exactly `record 2 of 2 · 111 B · trimmed in 1 place` or `record 4 of 4 · 111 B · trimmed in 1 place`, with no `· full`, and starts exactly one formatting request; a record added after it, then removed, with both events sent in either order, starts no request and leaves the preview's lines and change count as they were, under `record 3 of 4 · 111 B · full`, then `record 3 of 3 · 111 B · full`; nothing is raised or printed", function()
  local record = _J.FIXTURE_FILE_RECORDS[3]
  local trimmed_lines_of_record, full_lines_of_record =
    differing_forms_of(record, "the two forms of the fixture file's third record differ")
  ---@type string[][]
  local orders = { { "TextChanged", "CursorMoved" }, { "CursorMoved", "TextChanged" } }

  --- Opens the fixture file with the cursor on its third record and the
  --- preview showing it in full form; returns the file's window and buffer
  --- and the preview's window.
  ---@return integer file_window
  ---@return integer file_buffer
  ---@return integer preview_window
  local function open_with_the_third_record_shown_in_full_form()
    local file_window, file_buffer, preview_window = open_file_with_preview_shown(_J.FIXTURE_FILE_RECORDS, 3)
    _J.press_full_record_key_and_wait_for(preview_window, full_lines_of_record)
    forget_errors_and_messages()
    return file_window, file_buffer, preview_window
  end

  --- Sets lines `first` to `last` (end-exclusive, zero-based) of
  --- `file_buffer` to `replacement`, as `nvim_buf_set_lines()` does, which
  --- moves no cursor off the record's text, asserts that the cursor of
  --- `file_window` is on the record as record `number`, then sends the two
  --- events of `order`.
  ---@param file_window integer
  ---@param file_buffer integer
  ---@param first integer
  ---@param last integer
  ---@param replacement string[]
  ---@param number integer
  ---@param order string[]
  ---@param moment string when, for the failure message
  local function edit_and_send(file_window, file_buffer, first, last, replacement, number, order, moment)
    vim.api.nvim_buf_set_lines(file_buffer, first, last, true, replacement)
    assert_deep_eq(vim.api.nvim_win_get_cursor(file_window), { number, 0 }, moment .. " the file's cursor:")
    assert_eq(vim.api.nvim_get_current_line(), record, moment .. " the record under the file's cursor:")
    for _, event in ipairs(order) do
      vim.api.nvim_exec_autocmds(event, {})
    end
  end

  ---@class JsonlRenumberingEdit
  ---@field how string what the edit does, for the failure message
  ---@field first integer first line set, zero-based
  ---@field last integer line after the last one set, zero-based
  ---@field replacement string[] the lines set in their place
  ---@field number integer the record's number after the edit
  ---@field title string the title once the trimmed form is shown

  ---@type JsonlRenumberingEdit[]
  local edits_above = {
    {
      how = "with record 1 removed",
      first = 0,
      last = 1,
      replacement = {},
      number = 2,
      title = "record 2 of 2 · 111 B · trimmed in 1 place",
    },
    {
      how = "with a record added above it",
      first = 0,
      last = 0,
      replacement = { '{"id":0}' },
      number = 4,
      title = "record 4 of 4 · 111 B · trimmed in 1 place",
    },
  }
  for _, edit in ipairs(edits_above) do
    for _, order in ipairs(orders) do
      local moment = ("%s, then %s and %s,"):format(edit.how, order[1], order[2])
      local file_window, file_buffer, preview_window = open_with_the_third_record_shown_in_full_form()
      assert_one_request_shows(preview_window, function()
        edit_and_send(file_window, file_buffer, edit.first, edit.last, edit.replacement, edit.number, order, moment)
      end, trimmed_lines_of_record, edit.title, moment)
      assert_nothing_raised_or_printed()
    end
  end

  for _, order in ipairs(orders) do
    local moment = ("with a record added after it, then removed, each followed by %s and %s,"):format(
      order[1],
      order[2]
    )
    local file_window, file_buffer, preview_window = open_with_the_third_record_shown_in_full_form()
    local as_shown = preview_as_shown(preview_window)
    ---@type string[]
    local titles = {}
    local requests = _J.count_worker_requests_during(function()
      edit_and_send(file_window, file_buffer, 3, 3, { '{"id":4}' }, 3, order, moment .. " added,")
      _J.run_scheduled_callbacks()
      titles[#titles + 1] = title_in_winbar(preview_window)
      edit_and_send(file_window, file_buffer, 3, 4, {}, 3, order, moment .. " removed,")
      _J.run_scheduled_callbacks()
      titles[#titles + 1] = title_in_winbar(preview_window)
    end)
    _J.wait_for_every_request_to_return(requests)
    assert_eq(requests.started, 0, moment .. " formatting requests started:")
    assert_deep_eq(
      titles,
      { "record 3 of 4 · 111 B · full", "record 3 of 3 · 111 B · full" },
      moment .. " titles after each edit:"
    )
    assert_preview_unchanged(preview_window, as_shown.buffer, as_shown.lines, as_shown.change_count, moment)
    assert_nothing_raised_or_printed()
  end
end)

test("the full form keeps the record's key order and its numbers as written: on a record whose members are b, then a, an array of 30 items holding 1e3 and 12345678901234567890 among the 20 the trimmed form shows and 1.50, -0.0, 1E+2, 2e-10, -12345678901234567890123 and 0.1000 among the 10 it hides, then k, a string holding \\u00e9, \\/ and \\n, and k again, <leader>jR in the file leaves the preview's buffer holding exactly those members in that order, each number and escape as written and k twice; nothing is raised or printed", function()
  -- Long brackets: `\u00e9` and `\/` are JSON escapes, not Lua ones.
  local record = '{"b":1.0,"a":[1e3,12345678901234567890,'
    .. table.concat(vim.fn.range(1, 22), ",")
    .. [[,1.50,-0.0,1E+2,2e-10,-12345678901234567890123,0.1000],"k":1,"s":"caf\u00e9 a\/b\nc","k":2}]]
  -- Written out, never taken from the formatter: decoded and encoded again,
  -- the record would lose its key order, the second `k`, the digits of its
  -- numbers and its escapes.
  ---@type string[]
  local expected = { "{", '  "b": 1.0,', '  "a": [', "    1e3,", "    12345678901234567890," }
  vim.list_extend(expected, item_lines(1, 22, "    "))
  vim.list_extend(expected, {
    "    1.50,",
    "    -0.0,",
    "    1E+2,",
    "    2e-10,",
    "    -12345678901234567890123,",
    "    0.1000",
    "  ],",
    '  "k": 1,',
    [[  "s": "caf\u00e9 a\/b\nc",]],
    '  "k": 2',
    "}",
  })
  -- The trimmed form hides the last 10 items, so the numbers among them are
  -- seen only in the full form.
  assert_eq(trimmed_places(record), 1, "the record's trimmed places:")
  _H.assert_true(
    vim.tbl_contains(formatted_lines(record), "    … 10 more items"),
    "the trimmed form hides the last 10 items of the array"
  )
  assert_full_record_key_shows(record, expected)
end)

test("yanking the whole full preview gives the JSON text: with the second record of the fixture file shown in full form, in a preview <leader>jr opened and in one <leader>jR opened, ggyG typed in the preview's window, where no mapping matches gg, y or G, leaves in the unnamed register, linewise, exactly the preview's lines, one per line of its buffer, the string of 2,500 characters, which the window wraps over more screen rows than one, one line of them, and text that decodes to the record's value; after zM, which closes every line but the first and the last into one fold, ggyG yanks every line all the same; the preview's buffer keeps its lines and change count and is still not modifiable; nothing is raised", function()
  local record = _J.FIXTURE_FILE_RECORDS[2]
  local value_of_record = vim.json.decode(record)
  local text_of_record = value_of_record.text --[[@as string]]

  --- Types ggyG in the preview's window, then <C-w>h, and asserts that the
  --- unnamed register holds, linewise, exactly `preview_lines`, and text
  --- that decodes to the record's value.
  ---@param file_window integer
  ---@param file_buffer integer
  ---@param preview_window integer
  ---@param preview_lines string[] the preview's lines
  ---@param moment string when, for the failure message
  local function assert_ggyG_yanks_the_full_form(file_window, file_buffer, preview_window, preview_lines, moment)
    forget_errors_and_messages()
    -- Something else in the register first: a yank that did nothing shows.
    vim.fn.setreg('"', "not the record")
    type_in_the_preview_and_come_back(file_window, file_buffer, preview_window, "ggyG", { 2, 5 }, moment .. " then <C-w>h,")
    -- `G` moves linewise (:help G), so `yG` yanks whole lines: "V".
    assert_eq(vim.fn.getregtype('"'), "V", moment .. " type of the unnamed register:")
    assert_deep_eq(vim.fn.getreg('"', 1, true), preview_lines, moment .. " lines of the unnamed register:")
    local is_json, yanked_value = pcall(vim.json.decode, vim.fn.getreg('"'))
    _H.assert_true(is_json, moment .. " the unnamed register decodes: " .. tostring(yanked_value))
    _H.assert_true(
      _H.deep_equal(yanked_value, value_of_record),
      moment .. " the unnamed register decodes to the record's value:"
    )
    -- `ggyG` reports the lines it yanked in a message of its own (:help
    -- 'report'): only errors are checked.
    assert_eq(vim.v.errmsg, "", moment .. " error message:")
  end

  for _, opening in ipairs(ways_to_open_a_full_preview) do
    local moment = ("in a preview %s,"):format(opening.how)
    local file_window, file_buffer, preview_window = open_the_fixture_file_showing_its_record_in_full_form(opening, moment)
    local as_shown = preview_as_shown(preview_window)
    -- Before zM: see the_one_wrapped_line_holding.
    the_one_wrapped_line_holding(preview_window, text_of_record, moment)

    enter_the_preview(preview_window)
    -- The preview's own mappings are among those mapcheck() sees: `q` is one.
    _H.assert_true(vim.fn.mapcheck("q", "n") ~= "", moment .. " the preview's q is seen by mapcheck():")
    -- mapcheck() matches a mapping that begins with the keys or with which
    -- they begin (:help mapcheck()): `g`, `gg`, `ggy`, `y`, `yG`, and `G`
    -- after the operator.
    assert_eq(vim.fn.mapcheck("ggyG", "n"), "", moment .. " mapping matching ggyG in Normal mode:")
    assert_eq(vim.fn.mapcheck("yG", "n"), "", moment .. " mapping matching yG in Normal mode:")
    assert_eq(vim.fn.mapcheck("G", "o"), "", moment .. " mapping matching G in Operator-pending mode:")
    assert_ggyG_yanks_the_full_form(file_window, file_buffer, preview_window, as_shown.lines, moment .. " after ggyG,")

    type_in_the_preview_and_come_back(file_window, file_buffer, preview_window, "zM", { 2, 5 }, moment .. " after zM,")
    -- With every fold closed a yank still takes every line: an operator takes
    -- a closed fold as a whole (:help fold-behavior).
    assert_every_line_but_the_first_and_last_in_one_closed_fold(preview_window, moment .. " after zM,")
    assert_ggyG_yanks_the_full_form(file_window, file_buffer, preview_window, as_shown.lines, moment .. " after zM and ggyG,")

    assert_preview_as_it_was(preview_window, as_shown, moment .. " after the yanks,")
    assert_eq(vim.bo[as_shown.buffer].modifiable, false, moment .. " after the yanks, the preview's 'modifiable':")
    assert_eq(vim.bo[as_shown.buffer].modified, false, moment .. " after the yanks, the preview's 'modified':")
    -- The yanks' own reports are not left to a later case.
    forget_errors_and_messages()
  end
end)

--- Opens a JSONL file of `records` as the only window with its cursor on
--- record 2, opens the preview the way `opening` says, waits until every
--- formatting request the key started has returned and its result is
--- written, and asserts that the preview shows exactly `lines` under exactly
--- `title`. Returns the preview's window and the requests the key started.
---@param records string[]
---@param opening JsonlWayToOpenAFullPreview
---@param lines string[]
---@param title string
---@param moment string when, for the failure message
---@return integer preview_window
---@return JsonlWorkerRequests requests
local function open_and_assert_shown(records, opening, lines, title, moment)
  open_jsonl_file(records, 2)
  forget_errors_and_messages()
  ---@type integer
  local preview_window
  local requests = _J.count_worker_requests_during(function()
    preview_window = opening.open()
  end)
  _J.wait_for_every_request_to_return(requests)
  wait_for_preview_lines(preview_window, lines, nil, moment)
  assert_eq(title_in_winbar(preview_window), title, moment .. " title:")
  return preview_window, requests
end

--- Types `keys` in the file, waits until every formatting request they
--- started has returned and its result is written, and asserts that the
--- preview shows exactly `lines` under exactly `title`. Waiting on the
--- requests, not on the lines: the lines may be on screen already, and a
--- wait whose condition holds runs no event (`:help vim.wait()`). Returns
--- the requests the keys started.
---@param preview_window integer
---@param keys string
---@param lines string[]
---@param title string
---@param moment string when, for the failure message
---@return JsonlWorkerRequests requests
local function type_and_assert_shown(preview_window, keys, lines, title, moment)
  local requests = _J.count_worker_requests_during(function()
    type_keys(keys)
  end)
  _J.wait_for_every_request_to_return(requests)
  wait_for_preview_lines(preview_window, lines, nil, moment)
  assert_eq(title_in_winbar(preview_window), title, moment .. " title:")
  return requests
end

test("a record that is not valid JSON shows the decoder's message whichever form is asked for: on `{\"a\": 1,`, in a preview <leader>jr opened and then given <leader>jR, and in one <leader>jR opened, the body is exactly the decoder's message under exactly `record 2 of 3 · 8 B · not valid JSON`, never `· full`, before the press, after each of three presses waited for, and after three typed together; the message is drawn in no colour; nothing is raised or printed", function()
  local records = { '{"id":1}', '{"a": 1,', '{"id":3}' }
  local message = decoder_message(records[2])
  local title = "record 2 of 3 · 8 B · not valid JSON"

  for _, opening in ipairs(ways_to_open_a_full_preview) do
    local moment = ("in a preview %s,"):format(opening.how)
    local preview_window = open_and_assert_shown(records, opening, { message }, title, moment .. " opened,")
    if not opening.is_opened_by_full_record_key then
      type_and_assert_shown(preview_window, "<leader>jR", { message }, title, moment .. " after <leader>jR,")
    end
    assert_lines_shown_uncoloured(preview_window, { message }, moment .. " the decoder's message")

    for press = 1, 3 do
      type_and_assert_shown(preview_window, "<leader>jR", { message }, title, ("%s press %d of three,"):format(moment, press))
    end
    type_and_assert_shown(preview_window, "<leader>jR<leader>jR<leader>jR", { message }, title, moment .. " three typed together,")
    assert_lines_shown_uncoloured(preview_window, { message }, moment .. " after the presses, the decoder's message")
    assert_redraws_raised_nothing_or_printed()
  end
end)

test("a blank record is one empty line, with no formatting request, whichever form is asked for: on an empty record and on a record of only spaces and tabs, in a preview <leader>jr opened and then given <leader>jR, and in one <leader>jR opened, the body is exactly one empty line under exactly `record 2 of 3 · 0 B · empty line` or `record 2 of 3 · 4 B · empty line`, never `· full`, once opened and after each of two presses of <leader>jR in the file, the second asking for the other form; neither the opening nor a press starts a formatting request; nothing is raised or printed", function()
  ---@type { name: string, record: string, title: string }[]
  local blank_records = {
    { name = "an empty record", record = "", title = "record 2 of 3 · 0 B · empty line" },
    { name = "a record of only spaces and tabs", record = " \t \t", title = "record 2 of 3 · 4 B · empty line" },
  }
  for _, blank in ipairs(blank_records) do
    for _, opening in ipairs(ways_to_open_a_full_preview) do
      local moment = ("on %s, in a preview %s,"):format(blank.name, opening.how)
      local preview_window, requests =
        open_and_assert_shown({ '{"id":1}', blank.record, '{"id":3}' }, opening, { "" }, blank.title, moment .. " opened,")
      assert_eq(requests.started, 0, moment .. " opened, formatting requests started:")

      -- In a preview <leader>jr opened the first press asks for the full form
      -- and the second for the trimmed one; in one <leader>jR opened, the
      -- other way round.
      for press = 1, 2 do
        local pressed = ("%s press %d of <leader>jR,"):format(moment, press)
        requests = type_and_assert_shown(preview_window, "<leader>jR", { "" }, blank.title, pressed)
        assert_eq(requests.started, 0, pressed .. " formatting requests started:")
      end
      assert_nothing_raised_or_printed()
    end
  end
end)

test("on a record whose full form takes long to prepare, and on a small record, <leader>jR in the file returns with the preview still showing the trimmed form under its trimmed title, its buffer written no more, the full form arrives later while the case waits, and the main thread neither decodes nor formats the record while the preview opens or while it changes to the full form; nothing is raised or printed", function()
  ---@type { name: string, records: string[] }[]
  local files = {
    {
      name = "on a record whose full form takes long to prepare",
      records = { '{"id":1}', _J.record_slow_to_format_in_full_form_only() },
    },
    { name = "on the fixture file's second record, a small one", records = _J.FIXTURE_FILE_RECORDS },
  }
  for _, file in ipairs(files) do
    local moment = file.name .. ","
    -- Formatted here, before the seams are wrapped, so that the spec's own
    -- formatting is not counted.
    local trimmed_lines_of_record, full_lines_of_record =
      differing_forms_of(file.records[2], moment .. " the record's two forms differ")
    open_jsonl_file(file.records, 2)
    forget_errors_and_messages()

    -- The preview is opened inside the counting too: the counting loads the
    -- record preview afresh, and a preview opened before it would be unknown
    -- to the module `<leader>jR` reaches.
    local counts = count_main_thread_json_work(function()
      local preview_window = open_preview()
      wait_for_preview_lines(preview_window, trimmed_lines_of_record)
      local shown_before_key = preview_as_shown(preview_window)

      type_keys("<leader>jR")

      -- Read at once: a result is written only while Neovim waits
      -- (`:help vim.wait()`), and `nvim_feedkeys()` with mode "x" returns
      -- only once the key's mapping has run.
      assert_preview_as_it_was(preview_window, shown_before_key, moment .. " right after <leader>jR,")
      wait_for_many_preview_lines(preview_window, full_lines_of_record)
    end)

    assert_no_main_thread_json_work(counts, moment)
    assert_nothing_raised_or_printed()
  end
end)

test("a sideways motion made in the file while the full form of a record that takes long to prepare is being formatted has moved the cursor before the preview shows the full form", function()
  local record = _J.record_slow_to_format_in_full_form_only()
  local _, full_lines_of_record = differing_forms_of(record, "the record's two forms differ")
  local file_window, file_buffer, preview_window = open_file_with_preview_shown({ '{"id":1}', record }, 2)
  local shown_before_key = preview_as_shown(preview_window)
  forget_errors_and_messages()

  type_keys("<leader>jR")
  -- Sideways, so that the record under the cursor stays the one asked for in
  -- full form.
  move_in_the_file("l")

  assert_focus_in_the_file(file_window, file_buffer, { 2, 1 }, "after the motion,")
  assert_preview_as_it_was(preview_window, shown_before_key, "after the motion,")
  wait_for_many_preview_lines(preview_window, full_lines_of_record)
  assert_deep_eq(vim.api.nvim_win_get_cursor(file_window), { 2, 1 }, "cursor in the file once the full form is shown:")
  assert_nothing_raised_or_printed()
end)

test("on a record whose full form takes long to prepare and whose trimmed form is quick, the form asked for last is the one shown: <leader>jR twice in the file without waiting writes the trimmed form once, under `record 2 of 2 · 575 KB · trimmed in 1 place`, while the full form's request is still running, and the full form's result, arriving after it, leaves the preview's lines, change count and title as they were; three presses without waiting then end on the full form under `record 2 of 2 · 575 KB · full`, written once; each part waits until every request it started has returned; nothing is raised or printed", function()
  local record = _J.record_slow_to_format_in_full_form_only()
  local trimmed_lines_of_record, full_lines_of_record = differing_forms_of(record, "the record's two forms differ")
  local trimmed_title, full_title = "record 2 of 2 · 575 KB · trimmed in 1 place", "record 2 of 2 · 575 KB · full"
  local _, _, preview_window = open_file_with_preview_shown({ '{"id":1}', record }, 2)
  local preview_buffer = vim.api.nvim_win_get_buf(preview_window)
  local body_and_title = body_and_title_in(preview_window, trimmed_lines_of_record, full_lines_of_record)
  forget_errors_and_messages()

  -- Two presses: full form, then trimmed.
  local change_count_before = vim.api.nvim_buf_get_changedtick(preview_buffer)
  local requests = _J.count_worker_requests_during(function()
    type_keys("<leader>jR")
    type_keys("<leader>jR")
  end)
  -- Otherwise the case could pass merely because the full form's result
  -- arrived before the second press.
  assert_eq(requests.returned, 0, "after two presses, requests returned right after the keys:")
  wait_for_one_write(preview_buffer, change_count_before, "after two presses, once written,")
  assert_eq(body_and_title(_J.preview_lines(preview_window)), "the trimmed form under `" .. trimmed_title .. "`", "after two presses, once written:")
  assert_the_late_result_writes_nothing(preview_window, requests, "after two presses,")

  -- Three presses: full form, trimmed, full form. Whatever order the results
  -- arrive in, the full form is written once: an earlier request's result
  -- written too would raise the change count again.
  change_count_before = vim.api.nvim_buf_get_changedtick(preview_buffer)
  requests = _J.count_worker_requests_during(function()
    type_keys("<leader>jR")
    type_keys("<leader>jR")
    type_keys("<leader>jR")
  end)
  assert_eq(requests.returned, 0, "after three presses, requests returned right after the keys:")
  _J.wait_for_every_request_to_return(requests)
  assert_eq(requests.started, 3, "after three presses, requests started:")
  assert_eq(
    body_and_title(_J.preview_lines(preview_window)),
    "the full form under `" .. full_title .. "`",
    "after three presses, once every request returned:"
  )
  assert_eq(
    vim.api.nvim_buf_get_changedtick(preview_buffer),
    change_count_before + 1,
    "after three presses, the preview's change count once every request returned:"
  )
  assert_nothing_raised_or_printed()
end)

test("on a record of several megabytes whose two forms both take long to prepare, <leader>jR typed at once after <leader>jr opened the preview ends on the full form: once both requests have returned, whichever returned first, the preview holds the record's lines under `record 2 of 2 · 3.6 MB · full`, written once; nothing is raised or printed", function()
  local record = record_of_several_megabytes()
  -- The formatter trims nothing in an object, however many members it has,
  -- so the two forms have the same lines and only the title tells them
  -- apart.
  assert_eq(trimmed_places(record), 0, "places trimmed in the record:")
  local full_lines_of_record = full_lines(record)
  open_jsonl_file({ '{"id":1}', record }, 2)
  forget_errors_and_messages()

  ---@type integer
  local preview_window
  ---@type integer
  local change_count_when_opened
  local requests = _J.count_worker_requests_during(function()
    preview_window = open_preview()
    change_count_when_opened = vim.api.nvim_buf_get_changedtick(vim.api.nvim_win_get_buf(preview_window))
    type_keys("<leader>jR")
  end)
  -- Otherwise the case could pass merely because the trimmed form's result
  -- arrived before the press.
  assert_eq(requests.returned, 0, "requests returned right after <leader>jR:")
  _J.wait_for_every_request_to_return(requests)
  assert_eq(requests.started, 2, "requests started:")

  -- The order the two results arrive in differs from run to run. Were the
  -- trimmed form's result written after the full form's, the title would
  -- lack `· full`; were the full form's written after the trimmed form's, the
  -- change count would have risen twice.
  wait_for_many_preview_lines(preview_window, full_lines_of_record)
  assert_eq(title_in_winbar(preview_window), "record 2 of 2 · 3.6 MB · full", "once both requests returned, title:")
  assert_eq(
    vim.api.nvim_buf_get_changedtick(vim.api.nvim_win_get_buf(preview_window)),
    change_count_when_opened + 1,
    "once both requests returned, the preview's change count:"
  )
  assert_nothing_raised_or_printed()
end)

test("a full result that arrives after a move to another record is not written: on a record whose full form takes long to prepare, shown trimmed, <leader>jR in the file and a move with j onto a small record, with CursorMoved, before the full form's request has returned, write the small record's trimmed form once, under `record 3 of 3 · 111 B · trimmed in 1 place`, while that request is still running, and the full form's result, arriving after it, leaves the preview's lines, change count and title as they were; a move back with k then shows the large record trimmed, under `record 2 of 3 · 575 KB · trimmed in 1 place`, starting exactly one formatting request; nothing is raised or printed", function()
  local record = _J.record_slow_to_format_in_full_form_only()
  local small_record = _J.FIXTURE_FILE_RECORDS[3]
  local trimmed_lines_of_record = differing_forms_of(record, "the record's two forms differ")
  -- Two forms that differ, so that the lines show which form of the small
  -- record is written.
  local trimmed_lines_of_small_record = differing_forms_of(small_record, "the small record's two forms differ")
  local _, _, preview_window = open_file_with_preview_shown({ '{"id":1}', record, small_record }, 2)
  local preview_buffer = vim.api.nvim_win_get_buf(preview_window)
  local change_count_before = vim.api.nvim_buf_get_changedtick(preview_buffer)
  forget_errors_and_messages()

  local requests = _J.count_worker_requests_during(function()
    type_keys("<leader>jR")
    move_in_the_file("j")
  end)
  -- Otherwise the full form's request could have returned before the move.
  assert_eq(requests.returned, 0, "right after the key and the move, requests returned:")
  wait_for_preview_lines(preview_window, trimmed_lines_of_small_record, nil, "after the move,")
  assert_eq(title_in_winbar(preview_window), "record 3 of 3 · 111 B · trimmed in 1 place", "after the move, title:")
  assert_eq(vim.api.nvim_buf_get_changedtick(preview_buffer), change_count_before + 1, "after the move, the preview's change count:")
  assert_the_late_result_writes_nothing(preview_window, requests, "after the move,")

  move_and_wait_for_the_trimmed_form(
    preview_window,
    "k",
    trimmed_lines_of_record,
    "record 2 of 3 · 575 KB · trimmed in 1 place",
    "after k back,"
  )
  assert_nothing_raised_or_printed()
end)

test("a full result that arrives after the preview closed changes nothing: on a record whose full form takes long to prepare, <leader>jR in the file, in a preview <leader>jr opened or with no preview open, then the preview closed with <leader>jr in the file or by wiping its buffer out before the full form's request has returned, the preview stays closed once that request has returned: no window appears, no buffer is created, focus stays in the file, and nothing is raised or printed", function()
  local record = _J.record_slow_to_format_in_full_form_only()
  local trimmed_lines_of_record = formatted_lines(record)
  for _, opening in ipairs(ways_to_open_a_full_preview) do
    for _, how in ipairs(ways_to_close_while_formatting) do
      ---@type string
      local moment = opening.how .. ", closed with " .. how .. ","
      local file_window = open_jsonl_file({ '{"id":1}', record }, 2)
      local file_buffer = vim.api.nvim_win_get_buf(file_window)
      local buffers = vim.api.nvim_list_bufs()
      ---@type integer
      local preview_window
      if not opening.is_opened_by_full_record_key then
        preview_window = opening.open()
        wait_for_preview_lines(preview_window, trimmed_lines_of_record, nil, moment)
      end
      forget_errors_and_messages()

      local requests = _J.count_worker_requests_during(function()
        if opening.is_opened_by_full_record_key then
          preview_window = opening.open()
        else
          type_keys("<leader>jR")
        end
        close_the_preview(preview_window, how, moment)
      end)
      assert_the_preview_stays_closed_once_the_request_returned(requests, file_window, file_buffer, buffers, { 2, 0 }, moment)
    end
  end
end)

test("a full result that arrives after the preview closed changes nothing in the preview opened again: on a record whose full form takes long to prepare, <leader>jR in the file, in a preview <leader>jr opened or with no preview open, then the preview closed with <leader>jr in the file or by wiping its buffer out and opened again with <leader>jr on the same record before the full form's request has returned, the new preview shows the record trimmed, under `record 2 of 2 · 575 KB · trimmed in 1 place`, written once, and its lines, change count and title are as they were once that request has returned; nothing is raised or printed", function()
  local record = _J.record_slow_to_format_in_full_form_only()
  -- Two forms that differ, so that the lines show which form is written.
  local trimmed_lines_of_record = differing_forms_of(record, "the record's two forms differ")
  for _, opening in ipairs(ways_to_open_a_full_preview) do
    for _, how in ipairs(ways_to_close_while_formatting) do
      ---@type string
      local moment = opening.how .. ", closed with " .. how .. ","
      local file_window = open_jsonl_file({ '{"id":1}', record }, 2)
      local file_buffer = vim.api.nvim_win_get_buf(file_window)
      ---@type integer
      local preview_window
      if not opening.is_opened_by_full_record_key then
        preview_window = opening.open()
        wait_for_preview_lines(preview_window, trimmed_lines_of_record, nil, moment)
      end
      forget_errors_and_messages()

      ---@type integer
      local change_count_when_opened
      local requests = _J.count_worker_requests_during(function()
        if opening.is_opened_by_full_record_key then
          preview_window = opening.open()
        else
          type_keys("<leader>jR")
        end
        close_the_preview_before_the_next_key(preview_window, how, false, moment)
        preview_window = open_preview()
        change_count_when_opened = vim.api.nvim_buf_get_changedtick(vim.api.nvim_win_get_buf(preview_window))
      end)
      -- Otherwise the case could pass merely because the full form's result
      -- arrived before the preview opened again.
      assert_eq(requests.returned, 0, moment .. " requests returned when the preview opened again:")
      wait_for_preview_lines(preview_window, trimmed_lines_of_record, nil, moment)
      assert_eq(
        title_in_winbar(preview_window),
        "record 2 of 2 · 575 KB · trimmed in 1 place",
        moment .. " title of the preview opened again:"
      )
      assert_eq(
        vim.api.nvim_buf_get_changedtick(vim.api.nvim_win_get_buf(preview_window)),
        change_count_when_opened + 1,
        moment .. " change count of the preview opened again:"
      )
      assert_the_late_result_writes_nothing(preview_window, requests, moment)
      assert_preview_beside_the_file(file_window, preview_window, moment .. " once the old request returned,")
      assert_focus_in_the_file(file_window, file_buffer, { 2, 0 }, moment .. " once the old request returned,")
      assert_nothing_raised_or_printed()
    end
  end
end)

test("in a child Neovim holding only the JSONL file and its preview, opened with <leader>jR on a record of 3.9 MB whose full form is 339,311 lines and whose trimmed form is quick to prepare, :q or :qa typed while the full form is being formatted ends Neovim with exit code 0 within the time a case allows one result to arrive, and typed with the full form shown, under `record 2 of 2 · 3.9 MB · full`, and no request running ends it at once; nothing but the command typed is on its error output", function()
  local records = { '{"id":1}', record_of_3_9_megabytes_long_to_prepare_in_full_form() }
  assert_quit_ends_neovim_cleanly({
    {
      moment = "while the full form is being formatted,",
      records = records,
      cursor_record = 2,
      is_opened_in_full_form = true,
      typed_while_formatting = true,
      -- The exit may wait for the full form's request, which cannot be
      -- cancelled (`:help uv.cancel()`), and for nothing more.
      exit_limit_ms = _J.RESULT_LIMIT_MS,
      requests_returned = 0,
      -- Opened by <leader>jR, the preview has no title until its first write.
      title = "",
    },
    {
      moment = "with the full form shown and no request running,",
      records = records,
      cursor_record = 2,
      is_opened_in_full_form = true,
      typed_while_formatting = false,
      -- At once: far more than the few tens of milliseconds such a quit
      -- takes with 339,311 lines shown, and less than the full form of the
      -- record keeps a worker thread busy.
      exit_limit_ms = 500,
      requests_returned = 1,
      title = "record 2 of 2 · 3.9 MB · full",
    },
  })
end)

test("the full form is coloured as the trimmed form is: with the second record of the fixture file shown in full form, in a preview <leader>jr opened and in one <leader>jR opened, the first redraw that draws the full form draws its keys with JsonlRecordKey, `\"fixture\"` with JsonlRecordString and its items with JsonlRecordNumber; scrolled so that its items past the 20th are on screen they are drawn with JsonlRecordNumber, and scrolled to its last lines `12` with JsonlRecordNumber and true, false and null with JsonlRecordLiteral; brackets, commas, colons and indentation, on screen, are drawn with none of the five groups and no character with JsonlRecordTrimmed, the string's line scrolled to the top included; after <leader>jR again the trimmed form's marker line `… 10 more items` is drawn with JsonlRecordTrimmed; nothing is raised or printed", function()
  -- The coloured runs of each line of the full form but the string's, line
  -- 35, written out: a line of only brackets has none.
  ---@type table<integer, string[]>
  local runs_of_line = {
    [1] = {},
    [2] = { '"name" in JsonlRecordKey', '"fixture" in JsonlRecordString' },
    [3] = { '"items" in JsonlRecordKey' },
    [34] = {},
    [36] = { '"count" in JsonlRecordKey', "12 in JsonlRecordNumber" },
    [37] = { '"ok" in JsonlRecordKey', "true in JsonlRecordLiteral" },
    [38] = { '"off" in JsonlRecordKey', "false in JsonlRecordLiteral" },
    [39] = { '"none" in JsonlRecordKey', "null in JsonlRecordLiteral" },
    [40] = {},
  }
  -- The array's 30 items, one a line from line 4 on.
  for item = 1, 30 do
    runs_of_line[item + 3] = { ("%d in JsonlRecordNumber"):format(item) }
  end

  --- Types `keys` in the preview's window, from the file and back, redraws
  --- and returns the coloured text on screen, read straight after the redraw.
  ---@param preview_window integer
  ---@param keys string
  ---@return string[] coloured
  local function coloured_after_typing_in_the_preview(preview_window, keys)
    type_keys("<C-w>l" .. keys .. "<C-w>h")
    vim.cmd.redraw()
    return _J.coloured_text_on_screen(preview_window, PREVIEW_HIGHLIGHT_GROUPS)
  end

  --- Asserts that every line on screen in `preview_window` is on it whole and
  --- has its runs in `runs_of`, and that `coloured` is exactly those runs;
  --- returns the first and last line on screen.
  ---@param preview_window integer
  ---@param runs_of table<integer, string[]> the coloured runs of each line, written out
  ---@param coloured string[] the coloured text read after the redraw
  ---@param view string where the preview is scrolled, for the failure message
  ---@return integer first_line
  ---@return integer last_line
  local function assert_on_screen_coloured(preview_window, runs_of, coloured, view)
    -- Read after the redraw: before it, `w0` may be stale (`:help getpos()`).
    local first_line, last_line = vim.fn.line("w0", preview_window), vim.fn.line("w$", preview_window)
    ---@type string[]
    local expected = {}
    for line_number = first_line, last_line do
      local runs = assert(runs_of[line_number], ("%s, line %d on screen has its runs written out"):format(view, line_number))
      local line = _J.preview_lines(preview_window)[line_number]
      assert_bytes_on_screen(preview_window, line_number, 1, #line, ("%s, line %d"):format(view, line_number))
      for _, run in ipairs(runs) do
        expected[#expected + 1] = ("line %d: %s"):format(line_number, run)
      end
    end
    assert_deep_eq(coloured, expected, view .. ", coloured text:")
    return first_line, last_line
  end

  for _, opening in ipairs(ways_to_open_a_full_preview) do
    local moment = ("in a preview %s,"):format(opening.how)
    open_jsonl_file(_J.FIXTURE_FILE_RECORDS, 2)
    forget_errors_and_messages()
    local trimmed_lines_of_record, full_lines_of_record = forms_of_the_fixture_record()
    assert_deep_eq(
      { #full_lines_of_record, full_lines_of_record[35]:sub(1, 11) },
      { 40, '  "text": "' },
      moment .. " the full form's line count and the beginning of its string's line:"
    )
    local preview_window = opening.open()
    if not opening.is_opened_by_full_record_key then
      wait_for_preview_lines(preview_window, trimmed_lines_of_record, nil, moment)
      type_keys("<leader>jR")
    end
    -- Not yet in full form: the read below is made by the redraw that first
    -- draws it, inside the wait that first finds it.
    assert_deep_eq(
      _J.preview_lines(preview_window),
      opening.is_opened_by_full_record_key and { "" } or trimmed_lines_of_record,
      moment .. " right after the key, the preview's lines:"
    )

    local top_first, top_last = assert_on_screen_coloured(
      preview_window,
      runs_of_line,
      coloured_in_the_first_redraw_of(preview_window, full_lines_of_record),
      moment .. " in the first redraw that draws the full form"
    )
    local items_first, items_last = assert_on_screen_coloured(
      preview_window,
      runs_of_line,
      coloured_after_typing_in_the_preview(preview_window, "34Gzb"),
      moment .. " scrolled to its items past the 20th"
    )

    -- The string's line at the top, wrapped over every row of the window.
    local view = moment .. " with the string's line at the top"
    local coloured = coloured_after_typing_in_the_preview(preview_window, "35Gzt")
    assert_deep_eq(
      { vim.fn.line("w0", preview_window), coloured[1] },
      { 35, 'line 35: "text" in JsonlRecordKey' },
      view .. ", first line on screen and its first coloured run:"
    )
    for _, run in ipairs(coloured) do
      _H.assert_true(not vim.endswith(run, " in JsonlRecordTrimmed"), ("%s, %s is not the trim marker's:"):format(view, run))
    end

    local end_first, end_last = assert_on_screen_coloured(
      preview_window,
      runs_of_line,
      coloured_after_typing_in_the_preview(preview_window, "36Gzt"),
      moment .. " scrolled to its last lines"
    )
    -- Every line but the string's was on screen in one of the three views,
    -- and the items past the 20th, lines 24 to 33, in the second.
    assert_deep_eq(
      { top_first, items_first <= top_last + 1, items_first <= 24, items_last, end_first, end_last },
      { 1, true, true, 34, 36, #full_lines_of_record },
      moment .. " the lines on screen in each view:"
    )

    moment = moment .. " after <leader>jR again,"
    _J.press_full_record_key_and_wait_for(preview_window, trimmed_lines_of_record)
    coloured = coloured_after_typing_in_the_preview(preview_window, "25Gzb")
    assert_deep_eq(
      { trimmed_lines_of_record[24], trimmed_lines_of_record[25] },
      { "    … 10 more items", "  ]," },
      moment .. " the marker line and the line below it:"
    )
    -- Above the marker line the trimmed form's lines are the full form's.
    ---@type table<integer, string[]>
    local runs_of_trimmed_line = vim.list_slice(runs_of_line, 1, 23)
    runs_of_trimmed_line[24] = { "… 10 more items in JsonlRecordTrimmed" }
    runs_of_trimmed_line[25] = {}
    local first_line, last_line =
      assert_on_screen_coloured(preview_window, runs_of_trimmed_line, coloured, moment .. " scrolled to its marker line")
    assert_deep_eq({ first_line >= 4, last_line }, { true, 25 }, moment .. " the lines on screen:")
    assert_redraws_raised_nothing_or_printed()
  end
end)

test("a long string is in the string colour to its end: with the second record of the fixture file shown in full form, in a preview <leader>jr opened and in one <leader>jR opened, its string value of 2,500 characters, one line the preview's window wraps over more screen rows than it has, is drawn with JsonlRecordString in every cell of every character from its opening quote through its closing quote, read with its line at the top of the preview, scrolled down it with gj and with the cursor at its end; no character of the line is drawn with JsonlRecordTrimmed and the comma after it, on screen, in no colour; so is a string of 2,500 characters of two, three and four bytes, some two cells wide; nothing is raised or printed", function()
  --- Asserts that the preview in `preview_window` has one line holding
  --- `value`, the member `"text"` whose string value it is, followed by a
  --- comma, wrapped over more screen rows than the window has, and that,
  --- seen with that line at the top of the preview, then scrolled down it
  --- with `gj` a window's height less one screen row at a time to its last
  --- screen row, then with the preview's cursor at its end, every character
  --- from its opening quote through its closing quote is on screen in some
  --- view and drawn with JsonlRecordString in every view it is in, the key
  --- with JsonlRecordKey, and nothing else on the line in a colour: no
  --- character with JsonlRecordTrimmed, and the comma, on screen at the
  --- end, in none. In a view scrolled within the line, the run of the
  --- first character on screen, under `<<<`, is only checked to begin in
  --- NonText, the view before having read it on its last row.
  ---@param preview_window integer
  ---@param value string
  ---@param moment string when, for the failure message
  local function assert_string_line_coloured_to_its_end(preview_window, value, moment)
    local line_number, line_rows = the_one_wrapped_line_holding(preview_window, value, moment)
    local line = _J.preview_lines(preview_window)[line_number]
    local key = '  "text": '
    assert_eq(line, key .. '"' .. value .. '",', moment .. " the string's line:")
    -- `height` leaves out the winbar (`:help getwininfo()`).
    local window_rows = vim.fn.getwininfo(preview_window)[1].height
    _H.assert_true(
      line_rows > window_rows,
      ("%s the string's line, %d screen rows, is taller than the window, %d:"):format(moment, line_rows, window_rows)
    )
    local opening_quote, closing_quote = #key + 1, #line - 1
    local line_prefix = ("line %d: "):format(line_number)
    -- The first byte of the line no view has yet read in the string colour.
    local next_unread = opening_quote
    -- After `0zt` the cursor is on the line's first screen row, the
    -- window's first, and `gj` moves it down "[count] display lines"
    -- (`:help gj`), scrolling the window only once it leaves the last row:
    -- the first view keeps the line at the top with the cursor on the
    -- window's last row, and each next one scrolls a window's height less
    -- one row. Each step stays within the line: a `gj` past the buffer's
    -- last line fails and drops the keys typed after it.
    local cursor_row = window_rows
    local keys = ("%dG0zt%dgj"):format(line_number, cursor_row - 1)
    local is_at_the_end = false
    while true do
      type_in_the_preview_redrawing_it_there(keys)
      vim.cmd.redraw()
      local coloured =
        runs_beginning_with(_J.coloured_text_on_screen(preview_window, PREVIEW_HIGHLIGHT_GROUPS_AND_NON_TEXT), line_prefix)
      local view = ("%s after %s in the preview,"):format(moment, keys)
      assert_eq(vim.api.nvim_win_get_cursor(preview_window)[1], line_number, view .. " the preview's cursor line:")

      -- The first and last character of the line on screen, by their first
      -- bytes.
      ---@type integer?
      local first = nil
      ---@type integer?
      local last = nil
      for _, start in ipairs(vim.str_utf_pos(line)) do
        if vim.fn.screenpos(preview_window, line_number, start).row > 0 then
          first = first or start
          last = start
        end
      end
      _H.assert_true(first ~= nil, view .. " a character of the string's line is on screen:")
      ---@cast first -nil
      ---@cast last -nil

      ---@type string[]
      local expected = {}
      local string_start = opening_quote
      if first == 1 then
        expected[1] = line_prefix .. '"text" in JsonlRecordKey'
      else
        local first_character = line:sub(first, first + vim.str_utf_end(line, first))
        local under_the_marker = line_prefix .. first_character .. " in NonText"
        _H.assert_true(
          coloured[1] ~= nil and vim.startswith(coloured[1], under_the_marker),
          ("%s the first coloured run, %s, begins %s:"):format(view, tostring(coloured[1]), under_the_marker)
        )
        table.remove(coloured, 1)
        string_start = first + #first_character
      end
      local string_end = math.min(last + vim.str_utf_end(line, last), closing_quote)
      expected[#expected + 1] = ("%s%s in JsonlRecordString"):format(line_prefix, line:sub(string_start, string_end))
      assert_deep_eq(coloured, expected, view .. " coloured text of the string's line:")
      _H.assert_true(
        string_start <= next_unread,
        ("%s the string read from byte %d, none after byte %d left out:"):format(view, string_start, next_unread)
      )
      next_unread = math.max(next_unread, string_end + 1)

      if is_at_the_end then
        -- The comma, in no run, is on screen: drawn in no colour.
        assert_bytes_on_screen(preview_window, line_number, #line, #line, view .. " the comma after the string")
        break
      elseif cursor_row == line_rows then
        keys, is_at_the_end = line_number .. "G$", true
      else
        local rows_down = math.min(window_rows - 1, line_rows - cursor_row)
        keys, cursor_row = rows_down .. "gj", cursor_row + rows_down
      end
    end
    assert_eq(next_unread, closing_quote + 1, moment .. " the first byte of the string's line no view read in the string colour:")
  end

  for _, opening in ipairs(ways_to_open_a_full_preview) do
    local moment = ("in a preview %s,"):format(opening.how)
    local _, _, preview_window = open_the_fixture_file_showing_its_record_in_full_form(opening, moment)
    forget_errors_and_messages()
    ---@type { text: string }
    local fixture_record = vim.json.decode(_J.FIXTURE_FILE_RECORDS[2])
    assert_string_line_coloured_to_its_end(preview_window, fixture_record.text, moment)
    assert_redraws_raised_nothing_or_printed()
  end

  local value = ("é"):rep(1000) .. ("€"):rep(500) .. ("日"):rep(500) .. ("😀"):rep(500)
  assert_eq(vim.fn.strchars(value), 2500, "characters of the string of several bytes each:")
  local record = '{"text":"' .. value .. '","n":1}'
  local _, full_lines_of_record = differing_forms_of(record, "the record of a string of several bytes each has two forms")
  local _, _, preview_window = open_file_with_preview_shown({ '{"id":1}', record }, 2)
  forget_errors_and_messages()
  _J.press_full_record_key_and_wait_for(preview_window, full_lines_of_record)
  assert_string_line_coloured_to_its_end(preview_window, value, "with a string of several bytes each in full form,")
  assert_redraws_raised_nothing_or_printed()
end)

test("the full form folds, with every item in its array's fold: with the second record of the fixture file shown in full form, in a preview <leader>jr opened and in one <leader>jR opened, its lines have the fold levels their nesting implies, each of the array's 30 items one level deeper than the line that opens it, the 30th as the 1st, read in the preview's window with focus in the file's; with focus in the preview's window za on the 30th item closes the 30 items into one fold, the lines that open and close the array staying out of it and on screen directly above and below its fold line, which reads +-- 30 lines in Folded, and za again opens it; zM leaves the record's first and last line outside one closed fold and zR then leaves no line in a closed fold; nothing is raised or printed", function()
  for _, opening in ipairs(ways_to_open_a_full_preview) do
    local moment = ("in a preview %s,"):format(opening.how)
    local file_window, file_buffer, preview_window = open_the_fixture_file_showing_its_record_in_full_form(opening, moment)
    forget_errors_and_messages()

    -- `{`, the member before the array, `"items": [`, the 30 items, then
    -- `],`. The line numbers typed below are taken from these lines.
    local opening_line = 3
    local first_item_line = opening_line + 1
    local last_item_line = opening_line + 30
    local closing_line = last_item_line + 1
    local lines = _J.preview_lines(preview_window)
    ---@type string[]
    local around_the_items = { lines[opening_line], lines[first_item_line], lines[last_item_line], lines[closing_line] }
    assert_deep_eq(
      around_the_items,
      { '  "items": [', "    1,", "    30", "  ]," },
      moment .. " the lines that open the array, hold its first and last item and close it:"
    )

    -- Indentation folding gives a line its indent divided by the fold unit,
    -- 2 (`:help fold-indent`). The whole list is compared, so an item past
    -- the 20th at another level than the first fails it.
    ---@type integer[]
    local levels = { 0, 1, 1 }
    for line = first_item_line, last_item_line do
      levels[line] = 2
    end
    vim.list_extend(levels, { 1, 1, 1, 1, 1, 1, 0 })
    assert_fold_levels_read_from_the_file(file_window, preview_window, levels, moment)

    -- On an open fold za closes one level (`:help za`): typed on an item,
    -- not on `"items": [`, whose level-1 fold holds every member.
    type_in_the_preview_and_come_back(
      file_window,
      file_buffer,
      preview_window,
      last_item_line .. "Gza",
      { 2, 5 },
      moment .. " after za and <C-w>h,"
    )
    assert_one_closed_fold(
      preview_window,
      #lines,
      first_item_line,
      last_item_line,
      ("%s after za on line %d,"):format(moment, last_item_line)
    )
    assert_eq(fold_text_in(preview_window, first_item_line), "    +-- 30 lines", moment .. " after za, the fold's text:")

    -- `33G` scrolled `"items": [` off the top: `gg` brings it back, and
    -- `screenpos()` is right after a scroll only once a redraw has drawn
    -- it. A line in a closed fold is at its fold line (`:help screenpos()`).
    type_in_the_preview_and_come_back(file_window, file_buffer, preview_window, "gg", { 2, 5 }, moment .. " after gg and <C-w>h,")
    vim.cmd.redraw()
    ---@type integer[]
    local rows = {}
    for _, line in ipairs({ opening_line, first_item_line, closing_line }) do
      rows[#rows + 1] = vim.fn.screenpos(preview_window, line, 1).row
    end
    -- The 2,500-character string's line below is partly on screen too;
    -- its colours are another case's.
    local fold_lines =
      runs_beginning_with(_J.coloured_text_on_screen(preview_window, PREVIEW_HIGHLIGHT_GROUPS_AND_FOLDED), "fold line")
    assert_eq(rows[1] > 0, true, moment .. " after gg, the line that opens the array is on screen:")
    assert_deep_eq(
      rows,
      { rows[1], rows[1] + 1, rows[1] + 2 },
      moment .. " after gg, screen rows of the line that opens the array, the fold line and the line that closes it:"
    )
    assert_deep_eq(
      fold_lines,
      { fold_line_drawn_in_folded(preview_window, first_item_line, last_item_line, "    +-- 30 lines") },
      moment .. " after gg, fold lines on screen:"
    )

    type_in_the_preview_and_come_back(
      file_window,
      file_buffer,
      preview_window,
      last_item_line .. "Gza",
      { 2, 5 },
      moment .. " after za again and <C-w>h,"
    )
    assert_no_line_in_a_closed_fold(preview_window, moment .. " after za again,")

    type_in_the_preview_and_come_back(file_window, file_buffer, preview_window, "zM", { 2, 5 }, moment .. " after zM and <C-w>h,")
    assert_every_line_but_the_first_and_last_in_one_closed_fold(preview_window, moment .. " after zM,")
    type_in_the_preview_and_come_back(file_window, file_buffer, preview_window, "zR", { 2, 5 }, moment .. " after zR and <C-w>h,")
    assert_every_fold_open(preview_window, 2, moment .. " after zR,")
    assert_redraws_raised_nothing_or_printed()
  end
end)

test("each form appears from its top with every fold open: with the second record of the fixture file, <leader>jR in the file shows the full form after 25Gzt in the trimmed form, the trimmed form after za on two nested folds of the full form, the full form after zM in the trimmed form and the trimmed form after 25Gzt and zM in the full form, each from its first line after a redraw, with the preview's cursor on it, no line in a closed fold and its deepest lines at fold level 2; right after the key and on every call of the waiting condition until it arrives the preview keeps the form it showed, its title, its first line on screen, its cursor and its closed folds; so on a record whose full form takes long to prepare, after 12Gzt and zM in its trimmed form and 50000Gzt and zM in its full form, seen with the request running on two calls at least when the full form is asked for; nothing is raised or printed", function()
  --- Where the preview in `preview_window` is in the lines it shows and which
  --- of them are in a closed fold, read in its window: the first line on
  --- screen, the line of its cursor and the first and last line of each
  --- closed fold, e.g. "first line on screen 2, cursor on line 25, closed
  --- folds 2-39". It names folds, not lines, so that it stays short for a
  --- form of 100,000 lines. `foldclosed()` and `foldclosedend()` answer for
  --- the current window (`:help foldclosedend()`).
  ---@param preview_window integer
  ---@return string
  local function place_and_closed_folds_in(preview_window)
    return vim.api.nvim_win_call(preview_window, function()
      ---@type string[]
      local closed_folds = {}
      local line, last_line = 1, vim.fn.line("$")
      while line <= last_line do
        local fold_end = vim.fn.foldclosedend(line)
        if fold_end == -1 then
          line = line + 1
        else
          closed_folds[#closed_folds + 1] = ("%d-%d"):format(line, fold_end)
          line = fold_end + 1
        end
      end
      return ("first line on screen %d, cursor on line %d, closed folds %s"):format(
        vim.fn.line("w0"),
        vim.fn.line("."),
        #closed_folds == 0 and "none" or table.concat(closed_folds, ", ")
      )
    end)
  end

  --- Types `keys` in the preview in `preview_window`, with a redraw there,
  --- and asserts that they leave it at `place`, as
  --- `place_and_closed_folds_in` gives it: keys that silently did nothing
  --- would let the first line pass for the wrong reason.
  ---@param preview_window integer
  ---@param keys string
  ---@param place string
  ---@param moment string when, for the failure message
  local function type_in_the_preview_leaving_it_at(preview_window, keys, place, moment)
    type_in_the_preview_redrawing_it_there(keys)
    assert_eq(place_and_closed_folds_in(preview_window), place, ("%s after %s, the preview:"):format(moment, keys))
  end

  --- Presses <leader>jR in the file, with the preview in `preview_window`
  --- showing one form of a record, and asserts that on every call of the
  --- waiting condition until `expected`, the other form, arrives, the first
  --- of which runs right after the key, before any event is processed
  --- (`:help vim.wait()`), the preview shows the form it showed, under its
  --- title, at the place it showed it at; then that `expected` is shown,
  --- after a redraw, from its first line with the preview's cursor on it, no
  --- line in a closed fold and its deepest lines at fold level
  --- `deepest_level`. Returns how many calls of the waiting condition ran
  --- with the request running.
  ---@param preview_window integer
  ---@param body_and_title fun(lines: string[]): string as `body_and_title_in` gives it for the record shown
  ---@param expected string[] the form the press asks for
  ---@param deepest_level integer
  ---@param moment string when, for the failure messages
  ---@return integer calls_with_the_request_running
  local function press_and_watch_the_other_form_arrive(
    preview_window,
    body_and_title,
    expected,
    deepest_level,
    moment
  )
    local shown_before = ("%s, %s"):format(
      body_and_title(_J.preview_lines(preview_window)),
      place_and_closed_folds_in(preview_window)
    )
    local requests = _J.count_worker_requests_during(function()
      type_keys("<leader>jR")
    end)
    local calls_with_the_request_running = 0
    ---@param lines string[]
    local notes = notes_while_waiting_for_preview_lines(preview_window, expected, function(lines)
      if requests.returned == 0 then
        calls_with_the_request_running = calls_with_the_request_running + 1
      end
      return ("%s, %s"):format(body_and_title(lines), place_and_closed_folds_in(preview_window))
    end)
    assert_deep_eq(
      notes,
      { shown_before },
      moment .. " right after <leader>jR and until the other form arrived, the preview showed:"
    )
    wait_for_many_preview_lines(preview_window, expected)
    -- The first line a window shows is brought to its cursor by a redraw,
    -- and `line("w0")` reads it then (point 64's case).
    vim.cmd.redraw()
    assert_eq(
      place_and_closed_folds_in(preview_window),
      "first line on screen 1, cursor on line 1, closed folds none",
      moment .. " once the other form arrived, after a redraw, the preview:"
    )
    assert_eq(
      deepest_fold_level_in(preview_window),
      deepest_level,
      moment .. " once the other form arrived, fold level of its deepest lines:"
    )
    return calls_with_the_request_running
  end

  -- The fixture record's forms: trimmed 31 lines, full 40. Every line typed
  -- below is in both, so a place kept from the form before shows as that
  -- place, not as the last line; `za` is typed on lines in folds of two
  -- lines or more (`:help 'foldminlines'`), since `za` on no fold drops
  -- every key after it.
  local trimmed_lines_of_record, full_lines_of_record = forms_of_the_fixture_record()
  local _, _, preview_window = open_file_with_preview_shown(_J.FIXTURE_FILE_RECORDS, 2)
  local body_and_title = body_and_title_in(preview_window, trimmed_lines_of_record, full_lines_of_record)
  forget_errors_and_messages()

  type_in_the_preview_leaving_it_at(
    preview_window,
    "25Gzt",
    "first line on screen 25, cursor on line 25, closed folds none",
    "the trimmed form,"
  )
  press_and_watch_the_other_form_arrive(
    preview_window,
    body_and_title,
    full_lines_of_record,
    2,
    "after 25Gzt in the trimmed form,"
  )

  -- On an open fold `za` closes one level (`:help za`): on an item of the
  -- array its fold, then on the member after the array the level-1 fold
  -- that holds every member.
  type_in_the_preview_leaving_it_at(
    preview_window,
    "33Gza",
    "first line on screen 4, cursor on line 33, closed folds 4-33",
    "the full form,"
  )
  type_in_the_preview_leaving_it_at(
    preview_window,
    "39Gza",
    "first line on screen 2, cursor on line 39, closed folds 2-39",
    "the full form, after 33Gza,"
  )
  press_and_watch_the_other_form_arrive(
    preview_window,
    body_and_title,
    trimmed_lines_of_record,
    2,
    "after za on two folds of the full form,"
  )

  type_in_the_preview_leaving_it_at(
    preview_window,
    "zM",
    "first line on screen 1, cursor on line 1, closed folds 2-30",
    "the trimmed form,"
  )
  press_and_watch_the_other_form_arrive(
    preview_window,
    body_and_title,
    full_lines_of_record,
    2,
    "after zM in the trimmed form,"
  )

  type_in_the_preview_leaving_it_at(
    preview_window,
    "25Gzt",
    "first line on screen 25, cursor on line 25, closed folds none",
    "the full form,"
  )
  type_in_the_preview_leaving_it_at(
    preview_window,
    "zM",
    "first line on screen 2, cursor on line 25, closed folds 2-39",
    "the full form, after 25Gzt,"
  )
  press_and_watch_the_other_form_arrive(
    preview_window,
    body_and_title,
    trimmed_lines_of_record,
    2,
    "after 25Gzt and zM in the full form,"
  )
  assert_redraws_raised_nothing_or_printed()

  -- Trimmed 23 lines, full 100,000: the full form takes long enough to
  -- prepare for calls of the waiting condition to see the request running.
  -- The first call comes before any event is processed (`:help
  -- vim.wait()`), so a second one is what shows the preview while the
  -- worker is busy.
  local slow_record = _J.record_slow_to_format_in_full_form_only()
  local trimmed_lines_of_slow_record, full_lines_of_slow_record =
    differing_forms_of(slow_record, "the slow record's two forms differ")
  local _, _, slow_preview_window = open_file_with_preview_shown({ '{"id":1}', slow_record }, 2)
  local body_and_title_of_slow_record =
    body_and_title_in(slow_preview_window, trimmed_lines_of_slow_record, full_lines_of_slow_record)
  forget_errors_and_messages()

  ---@class JsonlFormChangeOnASlowRecord
  ---@field keys string typed in the preview before the press
  ---@field place_before string where the keys leave the preview
  ---@field expected string[] the form the press asks for
  ---@field is_full_form_asked_for boolean

  ---@type JsonlFormChangeOnASlowRecord[]
  local form_changes = {
    {
      keys = "12Gzt",
      place_before = "first line on screen 12, cursor on line 12, closed folds none",
      expected = full_lines_of_slow_record,
      is_full_form_asked_for = true,
    },
    {
      keys = "50000Gzt",
      place_before = "first line on screen 50000, cursor on line 50000, closed folds none",
      expected = trimmed_lines_of_slow_record,
      is_full_form_asked_for = false,
    },
    {
      keys = "zM",
      place_before = "first line on screen 1, cursor on line 1, closed folds 2-22",
      expected = full_lines_of_slow_record,
      is_full_form_asked_for = true,
    },
    {
      keys = "zM",
      place_before = "first line on screen 1, cursor on line 1, closed folds 2-99999",
      expected = trimmed_lines_of_slow_record,
      is_full_form_asked_for = false,
    },
  }
  for _, change in ipairs(form_changes) do
    local form_before = change.is_full_form_asked_for and "trimmed" or "full"
    type_in_the_preview_leaving_it_at(
      slow_preview_window,
      change.keys,
      change.place_before,
      ("on a record slow to format in full form, its %s form,"):format(form_before)
    )
    local moment = ("on a record slow to format in full form, after %s in its %s form,"):format(change.keys, form_before)
    local calls_with_the_request_running = press_and_watch_the_other_form_arrive(
      slow_preview_window,
      body_and_title_of_slow_record,
      change.expected,
      1,
      moment
    )
    if change.is_full_form_asked_for then
      _H.assert_true(
        calls_with_the_request_running >= 2,
        ("%s calls of the waiting condition with the request running, %d, are 2 at least:"):format(
          moment,
          calls_with_the_request_running
        )
      )
    end
  end
  assert_redraws_raised_nothing_or_printed()
end)

test("<leader>jR exists only in JSONL buffers: in a JSONL buffer it is mapped in Normal mode, local to the buffer, beside <leader>jr, and no mapping beginning with <leader>j is global; changing the JSONL buffer's filetype unmaps both keys and setting it back to jsonl maps both again, also after either key was unmapped by hand with :nunmap <buffer>, the filetype change then raising nothing and leaving neither key mapped; nothing is raised or printed", function()
  open_jsonl_file({ '{"id":1}', '{"id":2}' }, 1)
  forget_errors_and_messages()

  -- `:help :map-local`: `:nunmap <buffer>` removes a mapping local to the
  -- current buffer, as a user would; `detach` then finds that key unmapped
  -- (`:help E31`) when the filetype changes.
  ---@type { moment: string, unmapped_by_hand?: string, mappings_before: string[] }[]
  local filetype_changes = {
    { moment = "with both keys mapped,", mappings_before = leader_j_mappings_of_a_jsonl_buffer },
    {
      moment = "with <leader>jR unmapped by hand,",
      unmapped_by_hand = "<leader>jR",
      mappings_before = { leader_j_mappings_of_a_jsonl_buffer[2] },
    },
    {
      moment = "with <leader>jr unmapped by hand,",
      unmapped_by_hand = "<leader>jr",
      mappings_before = { leader_j_mappings_of_a_jsonl_buffer[1] },
    },
  }
  for _, change in ipairs(filetype_changes) do
    if change.unmapped_by_hand then
      vim.cmd("nunmap <buffer> " .. change.unmapped_by_hand)
    end
    assert_deep_eq(mappings_beginning_with_leader_j(), change.mappings_before, change.moment)
    vim.cmd("setlocal filetype=text")
    assert_eq(vim.v.errmsg, "", change.moment .. " error message after the filetype changed to text:")
    assert_deep_eq(mappings_beginning_with_leader_j(), {}, change.moment .. " after the filetype changed to text:")
    vim.cmd("setlocal filetype=jsonl")
    assert_deep_eq(
      mappings_beginning_with_leader_j(),
      leader_j_mappings_of_a_jsonl_buffer,
      change.moment .. " after the filetype was set back to jsonl:"
    )
  end
  assert_nothing_raised_or_printed()
end)

test("<leader>jR has one description wherever it is bound: in a JSONL buffer it is silent, with a description beginning `JSONL:` that says it toggles showing the record under the cursor in full, unlike <leader>jr's; the entry module's function that binds it, given another buffer and an action while the JSONL buffer is current, binds it in that buffer in Normal mode, local to it and silent, with the identical description, and the key there runs that action once; back in the JSONL buffer the key still opens the preview in full form; nothing is raised or printed", function()
  local file_window = open_jsonl_file({ '{"id":1}', '{"id":2}' }, 1)
  local file_buffer = vim.api.nvim_win_get_buf(file_window)
  forget_errors_and_messages()

  -- `:help mapping-dict`: `silent` is 1 for a `:map-silent` mapping.
  local in_the_file = vim.fn.maparg("<leader>jR", "n", false, true)
  assert_eq(
    in_the_file.desc,
    "JSONL: toggle showing the record under the cursor in full in the record preview",
    "in the JSONL buffer, description:"
  )
  _H.assert_true(
    in_the_file.desc ~= vim.fn.maparg("<leader>jr", "n", false, true).desc,
    "in the JSONL buffer, the description differs from <leader>jr's:"
  )
  assert_eq(in_the_file.silent, 1, "in the JSONL buffer, silent:")

  -- Bound while the JSONL buffer is still the current one, so that a
  -- function binding in the current buffer instead of the given one shows.
  local other_buffer = vim.api.nvim_create_buf(true, false)
  ---@type integer
  local presses = 0
  require("andrew.jsonl").bind_full_record_key(other_buffer, function()
    presses = presses + 1
  end)
  -- `maparg()` and `maplist()` read the current buffer's local mappings.
  vim.api.nvim_set_current_buf(other_buffer)

  assert_deep_eq(
    mappings_beginning_with_leader_j(),
    { leader_j_mappings_of_a_jsonl_buffer[1] },
    "in the buffer bound through the entry module's function:"
  )
  local in_the_other_buffer = vim.fn.maparg("<leader>jR", "n", false, true)
  assert_eq(in_the_other_buffer.silent, 1, "in the buffer bound through the entry module's function, silent:")

  local windows_before = vim.api.nvim_list_wins()
  type_keys("<leader>jR")
  assert_eq(presses, 1, "times the action ran after <leader>jR in the buffer bound through the entry module's function:")
  assert_deep_eq(
    vim.api.nvim_list_wins(),
    windows_before,
    "windows after <leader>jR in the buffer bound through the entry module's function:"
  )

  vim.api.nvim_set_current_buf(file_buffer)
  assert_deep_eq(
    mappings_beginning_with_leader_j(),
    leader_j_mappings_of_a_jsonl_buffer,
    "back in the JSONL buffer:"
  )
  local preview_window = _J.open_preview_in_full_form()
  wait_for_preview_lines(preview_window, full_lines('{"id":1}'), nil, "after <leader>jR back in the JSONL buffer,")
  assert_eq(presses, 1, "times the action ran after <leader>jR back in the JSONL buffer:")
  close_the_preview(preview_window, "<leader>jr in the file", "back in the JSONL buffer,")
  assert_nothing_raised_or_printed()
end)

test("with focus in the preview's window and the second record of the fixture file shown trimmed, <leader>jR there shows that record in full form under exactly `record 2 of 3 · 3 KB · full` and, pressed again, trimmed under exactly `record 2 of 3 · 3 KB · trimmed in 2 places`, each press starting exactly one formatting request, opening and closing no window and leaving focus in the preview's window in Normal mode; neither operation of the record source the preview was opened with is called; there the key is mapped in Normal mode, local to the preview's buffer, with the description it has in the JSONL buffer, beside <leader>jr; q, and <leader>jr, typed there then still close the preview; nothing is raised or printed", function()
  local trimmed_lines_of_record, full_lines_of_record = forms_of_the_fixture_record()
  ---@type { form: string, lines: string[], title: string }[]
  local presses = {
    { form = "full", lines = full_lines_of_record, title = "record 2 of 3 · 3 KB · full" },
    { form = "trimmed", lines = trimmed_lines_of_record, title = "record 2 of 3 · 3 KB · trimmed in 2 places" },
  }

  --- Asserts that focus is in `preview_window`, on `preview_buffer`, in
  --- Normal mode.
  ---@param preview_window integer
  ---@param preview_buffer integer
  ---@param moment string when, for the failure message
  local function assert_focus_in_the_preview(preview_window, preview_buffer, moment)
    assert_eq(vim.api.nvim_get_current_win(), preview_window, moment .. " current window:")
    assert_eq(vim.api.nvim_get_current_buf(), preview_buffer, moment .. " current buffer:")
    assert_eq(vim.api.nvim_get_mode().mode, "n", moment .. " mode:")
  end

  for _, closing_key in ipairs({ "q", "<leader>jr" }) do
    local moment = ("in the run closed by %s,"):format(closing_key)
    local file_window = open_jsonl_file(_J.FIXTURE_FILE_RECORDS, 2)
    local file_buffer = vim.api.nvim_win_get_buf(file_window)
    put_the_cursor_in_column_5_of_record_2(file_window)

    local preview_window, source_calls = _J.open_preview_counting_source_calls()
    wait_for_preview_lines(preview_window, trimmed_lines_of_record, nil, moment .. " once opened,")
    -- The wrappers count: the opening press asked and fetched.
    _H.assert_true(source_calls.asks > 0, moment .. " the record source was asked when the preview opened:")
    _H.assert_true(source_calls.fetches > 0, moment .. " the record source was fetched from when the preview opened:")

    local window_below = open_a_window_below_the_preview(preview_window)
    enter_the_preview(preview_window)
    local preview_buffer = vim.api.nvim_win_get_buf(preview_window)
    assert_deep_eq(
      mappings_beginning_with_leader_j(),
      leader_j_mappings_of_a_jsonl_buffer,
      moment .. " mappings beginning with <leader>j in the preview:"
    )
    local windows_before = vim.api.nvim_list_wins()
    source_calls.asks, source_calls.fetches = 0, 0
    forget_errors_and_messages()

    for _, press in ipairs(presses) do
      local press_moment = ("%s for the %s form,"):format(moment, press.form)
      assert_one_request_shows(preview_window, function()
        type_keys("<leader>jR")
        -- Right after the key, before any wait, in which results are written.
        assert_focus_in_the_preview(preview_window, preview_buffer, press_moment .. " right after <leader>jR,")
        assert_deep_eq(vim.api.nvim_list_wins(), windows_before, press_moment .. " right after <leader>jR, windows:")
      end, press.lines, press.title, press_moment)
      assert_focus_in_the_preview(preview_window, preview_buffer, press_moment .. " once the form arrived,")
      assert_deep_eq(vim.api.nvim_list_wins(), windows_before, press_moment .. " once the form arrived, windows:")
    end
    -- Read before the closing key, whose return to the file asks the source.
    assert_eq(source_calls.asks, 0, moment .. " times the record source was asked by <leader>jR in the preview:")
    assert_eq(source_calls.fetches, 0, moment .. " records fetched by <leader>jR in the preview:")

    assert_closed_starting_no_request(function()
      type_keys(closing_key)
    end, { "row", { { "leaf", file_window }, { "leaf", window_below } } }, file_window, file_buffer, moment)
    assert_nothing_raised_or_printed()
  end
end)

test("the full form works from any record source: called with a record source over a buffer of prose, which makes line 3 record 30 of 340 and gives its JSON text, holding an array of 30 items, from a table, the record preview's `toggle_full` opens the preview to the right of that buffer's window, focus left there, showing exactly the formatter's lines for that text with no limits under exactly `record 30 of 340 · 108 B · full`, and called again shows exactly its trimmed lines under exactly `record 30 of 340 · 108 B · trimmed in 1 place`, each call starting exactly one formatting request; <leader>jR in a JSONL buffer goes through the same `toggle_full`, called once per press with a record source over that buffer, never `toggle`; nothing is raised or printed", function()
  local record = '{"name":"thirty","items":' .. _J.json_array_of_numbers(30) .. "}"
  assert_eq(trimmed_places(record), 1, "record 30's trimmed places:")
  local trimmed_lines_of_record, full_lines_of_record = differing_forms_of(record, "record 30's two forms differ")
  local prose_window, source = open_prose_with_a_record_source(record)
  forget_errors_and_messages()
  ---@type integer
  local preview_window

  local requests = _J.count_worker_requests_during(function()
    preview_window = _J.window_added_by("toggle_full", function()
      require("andrew.jsonl.record_preview").toggle_full(source)
    end)
    wait_for_preview_lines(preview_window, full_lines_of_record, nil, "after toggle_full,")
  end)

  _J.wait_for_every_request_to_return(requests)
  assert_eq(requests.started, 1, "after toggle_full, formatting requests started:")
  assert_eq(title_in_winbar(preview_window), "record 30 of 340 · 108 B · full", "after toggle_full, title:")
  assert_windows_side_by_side({ prose_window, preview_window }, "after toggle_full,")
  assert_eq(vim.api.nvim_get_current_win(), prose_window, "after toggle_full, current window:")
  assert_one_request_shows(preview_window, function()
    require("andrew.jsonl.record_preview").toggle_full(source)
  end, trimmed_lines_of_record, "record 30 of 340 · 108 B · trimmed in 1 place", "after toggle_full again,")

  local file_window = open_jsonl_file({ '{"id":1}', record, '{"id":3}' }, 2)
  local file_buffer = vim.api.nvim_win_get_buf(file_window)
  -- Runs the close the wipe-out of the prose's preview deferred.
  _J.run_scheduled_callbacks()
  ---@type string[]
  local calls = {}
  ---@param operation JsonlRecordPreviewOperation
  ---@param key_source JsonlRecordSource
  local function record_call(operation, key_source)
    calls[#calls + 1] = ("%s, with a record source over the JSONL buffer: %s"):format(operation, key_source.buffer == file_buffer)
  end
  _J.with_the_record_preview_operations_wrapped(function()
    local key_preview_window = _J.open_preview_in_full_form()
    wait_for_preview_lines(key_preview_window, full_lines_of_record, nil, "after <leader>jR,")
    assert_eq(title_in_winbar(key_preview_window), "record 2 of 3 · 108 B · full", "after <leader>jR, title:")
    _J.press_full_record_key_and_wait_for(key_preview_window, trimmed_lines_of_record)
    assert_eq(
      title_in_winbar(key_preview_window),
      "record 2 of 3 · 108 B · trimmed in 1 place",
      "after <leader>jR again, title:"
    )
  end, record_call)

  assert_deep_eq(calls, {
    "toggle_full, with a record source over the JSONL buffer: true",
    "toggle_full, with a record source over the JSONL buffer: true",
  }, "calls on the record preview by the two presses of <leader>jR:")
  assert_nothing_raised_or_printed()
end)

test("`<leader>jR` with the cursor on no record leaves the preview as it is: with a record source that answers none on the lines between its records and the cursor on such a line, the record preview's `toggle_full` leaves a preview showing record 12 trimmed, and one showing it in full form, with its windows, its lines, their change count and its title as they were, fetching no record and starting no formatting request; with no preview open it opens one, fetching no record and raising nothing, and a move onto record 12 then shows exactly its trimmed lines under exactly `record 12 of 340 · 107 B · trimmed in 1 place`, starting exactly one formatting request; nothing is raised or printed", function()
  ---@type table<integer, string>
  local text_of_record = {
    [12] = '{"turn":"first","items":' .. _J.json_array_of_numbers(30) .. "}",
    [13] = '{"turn":"second","steps":2}',
    [14] = '{"turn":"third"}',
  }
  assert_eq(trimmed_places(text_of_record[12]), 1, "record 12's trimmed places:")
  local trimmed_lines_of_record, full_lines_of_record =
    differing_forms_of(text_of_record[12], "record 12's two forms differ")
  local trimmed_title = "record 12 of 340 · 107 B · trimmed in 1 place"

  --- Opens the preview with `operation` on record 12, waits for it to show
  --- `lines` under `title`, moves the cursor onto the line of none below
  --- record 12 and asserts that `toggle_full` there fetches no record,
  --- starts no formatting request and leaves the windows and the preview as
  --- they were, the title still `title`, once every request has returned.
  ---@param operation JsonlRecordPreviewOperation
  ---@param lines string[]
  ---@param title string
  ---@param moment string when, for the failure message
  local function assert_toggle_full_on_none_leaves_the_preview(operation, lines, title, moment)
    local prose_window, source, source_calls = open_prose_with_lines_of_no_record(text_of_record)
    vim.api.nvim_win_set_cursor(prose_window, { 1, 0 })
    forget_errors_and_messages()
    local preview_window = _J.window_added_by(operation, function()
      require("andrew.jsonl.record_preview")[operation](source)
    end)
    wait_for_preview_lines(preview_window, lines, nil, moment)
    assert_eq(title_in_winbar(preview_window), title, moment .. " title:")

    move_in_the_file("j")
    assert_deep_eq(vim.api.nvim_win_get_cursor(prose_window), { 2, 0 }, moment .. " after the move onto none, cursor:")
    moment = moment .. " after toggle_full on none,"
    assert_fetches_nothing_and_leaves_the_preview(preview_window, source_calls, function()
      require("andrew.jsonl.record_preview").toggle_full(source)
    end, moment)
    assert_eq(title_in_winbar(preview_window), title, moment .. " title:")
    assert_nothing_raised_or_printed()
  end

  assert_toggle_full_on_none_leaves_the_preview(
    "toggle",
    trimmed_lines_of_record,
    trimmed_title,
    "with record 12 shown trimmed,"
  )
  assert_toggle_full_on_none_leaves_the_preview(
    "toggle_full",
    full_lines_of_record,
    "record 12 of 340 · 107 B · full",
    "with record 12 shown in full form,"
  )

  local _, source, source_calls = open_prose_with_lines_of_no_record(text_of_record)
  forget_errors_and_messages()
  local window_count = #vim.api.nvim_tabpage_list_wins(0)
  local preview_window = _J.window_added_by("toggle_full on none", function()
    require("andrew.jsonl.record_preview").toggle_full(source)
  end)
  _J.run_scheduled_callbacks()
  assert_eq(#vim.api.nvim_tabpage_list_wins(0), window_count + 1, "after toggle_full on none, windows:")
  assert_eq(source_calls.fetches, 0, "after toggle_full on none, records fetched:")
  assert_nothing_raised_or_printed()

  move_and_wait_for_the_trimmed_form(
    preview_window,
    "k",
    trimmed_lines_of_record,
    trimmed_title,
    "after the move from none onto record 12,"
  )
  assert_nothing_raised_or_printed()
end)

test("two JSONL files each keep their own form: with two JSONL files side by side, each with its preview open on its second record trimmed, <leader>jR in the first shows that record in full form and leaves the second's preview as it was, and <leader>jR in the second then shows the second's record in full form and leaves the first's as it was; a move to another record in the second file shows it trimmed and leaves the first's preview as it was, and <leader>jR in the first then shows its record trimmed, each press and the move starting exactly one formatting request; with the first file's record slow to format in full form, <leader>jR in the first file and then in the second writes the first's full result, arriving after the second's, into the first file's preview only; nothing is raised or printed", function()
  local second_records = {
    '{"b":1}',
    '{"b":"second","list":' .. _J.json_array_of_numbers(40) .. "}",
    '{"b":3,"more":' .. _J.json_array_of_numbers(25) .. "}",
  }
  local trimmed_lines_of_record, full_lines_of_record = forms_of_the_fixture_record()
  local _, full_lines_of_second_record =
    differing_forms_of(second_records[2], "the second file's record 2's two forms differ")
  local first_window = open_jsonl_file(_J.FIXTURE_FILE_RECORDS, 2)
  local second_window = open_a_second_jsonl_file_to_the_right(second_records, 2)
  forget_errors_and_messages()
  local first_preview, second_preview =
    open_a_preview_in_each(first_window, _J.FIXTURE_FILE_RECORDS[2], second_window, second_records[2])

  -- In this order: a form kept for the module rather than for each file's
  -- preview is caught by the second press, which would find "full" already
  -- set, and by the last, which would find it cleared by the move.
  assert_only_its_preview_changes(
    first_window,
    function()
      type_keys("<leader>jR")
    end,
    first_preview,
    full_lines_of_record,
    "record 2 of 3 · 3 KB · full",
    second_preview,
    "after <leader>jR in the first file,"
  )
  assert_only_its_preview_changes(
    second_window,
    function()
      type_keys("<leader>jR")
    end,
    second_preview,
    full_lines_of_second_record,
    "record 2 of 3 · 134 B · full",
    first_preview,
    "after <leader>jR in the second file,"
  )
  assert_only_its_preview_changes(
    second_window,
    function()
      move_in_the_file("j")
    end,
    second_preview,
    formatted_lines(second_records[3]),
    "record 3 of 3 · 82 B · trimmed in 1 place",
    first_preview,
    "after the move to record 3 in the second file,"
  )
  assert_only_its_preview_changes(
    first_window,
    function()
      type_keys("<leader>jR")
    end,
    first_preview,
    trimmed_lines_of_record,
    "record 2 of 3 · 3 KB · trimmed in 2 places",
    second_preview,
    "after <leader>jR in the first file again,"
  )

  vim.api.nvim_set_current_win(second_window)
  close_the_preview(second_preview, "<leader>jr in the file", "after <leader>jr in the second file,")
  vim.api.nvim_set_current_win(first_window)
  close_the_preview(first_preview, "<leader>jr in the file", "after <leader>jr in the first file,")
  _J.run_scheduled_callbacks()
  assert_nothing_raised_or_printed()

  local slow_records = { '{"id":1}', _J.record_slow_to_format_in_full_form_only(), _J.FIXTURE_FILE_RECORDS[3] }
  first_window = open_jsonl_file(slow_records, 2)
  second_window = open_a_second_jsonl_file_to_the_right(second_records, 2)
  forget_errors_and_messages()
  -- Each preview starts one request here and one at its <leader>jR: a
  -- result checked against the serial of the wrong file's preview would
  -- find it equal.
  first_preview, second_preview = open_a_preview_in_each(first_window, slow_records[2], second_window, second_records[2])
  vim.api.nvim_set_current_win(first_window)
  _J.run_scheduled_callbacks()
  local first_preview_before_the_keys = preview_as_shown(first_preview)

  -- Focus stays in the second file's window from its key on, so that a
  -- result written into the current window's preview would show.
  local requests = _J.count_worker_requests_during(function()
    type_keys("<leader>jR")
    vim.api.nvim_set_current_win(second_window)
    type_keys("<leader>jR")
    wait_for_preview_lines(second_preview, full_lines_of_second_record, nil, "after <leader>jR in the second file,")
  end)

  assert_eq(
    title_in_winbar(second_preview),
    "record 2 of 3 · 134 B · full",
    "after <leader>jR in the second file, title:"
  )
  assert_preview_as_it_was(
    first_preview,
    first_preview_before_the_keys,
    "when the second file's full form was written, the first file's preview,"
  )
  assert_the_late_result_writes_nothing(
    second_preview,
    requests,
    "after <leader>jR in the first file and then in the second, the second file's preview,"
  )
  wait_for_many_preview_lines(first_preview, full_lines(slow_records[2]))
  assert_eq(
    title_in_winbar(first_preview),
    "record 2 of 3 · 575 KB · full",
    "once the first file's full result has returned, title of the first file's preview:"
  )
  assert_windows_side_by_side(
    { first_window, first_preview, second_window, second_preview },
    "once the first file's full result has returned,"
  )
  assert_eq(vim.api.nvim_get_current_win(), second_window, "current window:")
  assert_nothing_raised_or_printed()
end)

test("the number in the title is the one the formatter returns with the lines, not a count of their markers: beside an unedited copy of the record preview, a formatter that shows a record whole but reports 7 trimmed places gives `· trimmed in 7 places`", function()
  local record = '{"id":1}'
  open_jsonl_file({ record }, 1)

  with_a_copy_of_the_record_preview_behind_the_key({
    "local real_format = json_formatter.format",
    "json_formatter.format = function(text, limits) return (real_format(text, limits)), 7 end",
  }, function()
    local preview_window = open_preview()

    wait_for_preview_lines(preview_window, formatted_lines(record))
    assert_eq(title_in_winbar(preview_window), "record 1 of 1 · 8 B · trimmed in 7 places", "title:")
  end)
end)

test("back in the trimmed form the count in the title is the one the formatter returned with that request's lines: beside an unedited copy of the record preview, a formatter that reports 7 trimmed places, then 9 from before the second press of <leader>jR, gives `· trimmed in 7 places`, `· full`, then `· trimmed in 9 places` on the second record of the fixture file", function()
  local trimmed_lines_of_record, full_lines_of_record = forms_of_the_fixture_record()
  -- Each request runs the formatter in a new Lua state of a worker thread
  -- (`:help luv_work_ctx_t:queue()`), which keeps no variable between
  -- requests, so the count the stand-in reports is read from a file.
  local reported_places_file = vim.fn.tempname()
  vim.fn.writefile({ "7" }, reported_places_file)
  open_jsonl_file(_J.FIXTURE_FILE_RECORDS, 2)

  with_a_copy_of_the_record_preview_behind_the_key({
    "local real_format = json_formatter.format",
    "json_formatter.format = function(text, limits)",
    ("  local file = assert(io.open(%q))"):format(reported_places_file),
    "  local reported_places = tonumber(file:read('*l'))",
    "  file:close()",
    "  return (real_format(text, limits)), reported_places",
    "end",
  }, function()
    local preview_window = open_preview()
    wait_for_preview_lines(preview_window, trimmed_lines_of_record)
    assert_eq(title_in_winbar(preview_window), "record 2 of 3 · 3 KB · trimmed in 7 places", "opened, title:")
    _J.press_full_record_key_and_wait_for(preview_window, full_lines_of_record)
    assert_eq(title_in_winbar(preview_window), "record 2 of 3 · 3 KB · full", "in full form, title:")
    vim.fn.writefile({ "9" }, reported_places_file)

    _J.press_full_record_key_and_wait_for(preview_window, trimmed_lines_of_record)

    assert_eq(
      title_in_winbar(preview_window),
      "record 2 of 3 · 3 KB · trimmed in 9 places",
      "after the second press, title:"
    )
  end)
end)

test("a formatter whose default limits differ, beside an unedited copy of the record preview, changes what the preview shows", function()
  ---@type JsonTrimLimits
  local other_limits = { array_items = 2, string_characters = 3 }
  -- Keys of at most 3 characters: the string limit trims keys too.
  local record = '{"ids":[1,2,3,4,5],"t":"abcdef"}'
  local expected = (json_formatter.format(record, other_limits))
  _H.assert_false(_H.deep_equal(expected, formatted_lines(record)), "the other limits trim the record differently:")
  open_jsonl_file({ record }, 1)

  with_a_copy_of_the_record_preview_behind_the_key({
    ("json_formatter.DEFAULT_LIMITS = { array_items = %d, string_characters = %d }"):format(
      other_limits.array_items,
      other_limits.string_characters
    ),
  }, function()
    local preview_window = open_preview()

    wait_for_preview_lines(preview_window, expected)
  end)
end)

test("beside an unedited copy of the record preview, a formatter that raises in the worker thread makes the error it raised the preview's body, one line per line of it, under a title ending in `· formatting failed`, never `· not valid JSON`, also after a move from a record that is not valid JSON; nothing is raised or printed, and <leader>jr still closes the preview", function()
  local records = { '{"id":1}', '{"a": 1,' }
  local message = decoder_message(records[2])
  local file_window = open_jsonl_file(records, 1)
  forget_errors_and_messages()

  with_a_copy_of_the_record_preview_behind_the_key({
    'json_formatter.format = function() error("the formatter broke\\nin the worker thread", 0) end',
  }, function()
    local preview_window = open_preview()

    wait_for_preview_lines(preview_window, { "the formatter broke", "in the worker thread" })
    assert_eq(title_in_winbar(preview_window), "record 1 of 2 · 8 B · formatting failed", "opened on record 1, title:")

    move_in_the_file("j")

    wait_for_preview_lines(preview_window, { message })
    assert_eq(title_in_winbar(preview_window), "record 2 of 2 · 8 B · not valid JSON", "after the move to record 2, title:")

    move_in_the_file("k")

    wait_for_preview_lines(preview_window, { "the formatter broke", "in the worker thread" })
    assert_eq(
      title_in_winbar(preview_window),
      "record 1 of 2 · 8 B · formatting failed",
      "after the move back from record 2, title:"
    )

    type_keys("<leader>jr")

    assert_deep_eq(vim.fn.winlayout(), { "leaf", file_window }, "after the second <leader>jr, layout:")
  end)
  assert_nothing_raised_or_printed()
end)

---@class JsonlUnloadableFormatter
---@field name string how it cannot be loaded, for the failure message
---@field formatter_changes string[]? the lines handed to `with_a_copy_of_the_record_preview_behind_the_key`; nil for no file at all

--- The formatter files a copy of the record preview cannot load: none beside
--- it, and one that does not compile.
---@type JsonlUnloadableFormatter[]
local unloadable_formatters = {
  { name = "missing" },
  { name = "not compiling", formatter_changes = { "this is not Lua" } },
}

--- Puts an unedited copy of the record preview behind the key beside
--- `formatter`, as `with_a_copy_of_the_record_preview_behind_the_key` does,
--- asserts that the formatter's file does not load, and runs `action` with
--- the error loading it. The copy tried to load the file on the main thread
--- when it loaded, and `dofile` raises for it (`:help dofile()`) with the
--- message the worker thread gets too; it holds the file's temporary path.
---@param formatter JsonlUnloadableFormatter
---@param action fun(load_error: string)
local function with_a_copy_beside_an_unloadable_formatter(formatter, action)
  with_a_copy_of_the_record_preview_behind_the_key(
    formatter.formatter_changes,
    ---@param formatter_path string
    function(formatter_path)
      local is_loaded, load_error = pcall(dofile, formatter_path)
      _H.assert_false(is_loaded, "the " .. formatter.name .. " formatter loads:")
      action(tostring(load_error))
    end
  )
end

test("a formatter file that cannot be loaded, missing beside the copy of the record preview or not compiling, in the worker thread and on the main thread alike, makes the error loading it raised the preview's body under a title ending in `· formatting failed`; nothing is raised or printed, and <leader>jr still closes the preview, typed at once or after six :redraw!, which raise and print nothing once the event loop has run", function()
  for _, formatter in ipairs(unloadable_formatters) do
    -- Each close is the first preview of a copy of its own: one typed with
    -- nothing run since the body was written, one once the event loop has
    -- run.
    for _, redraw_count in ipairs({ 0, 6 }) do
      local moment =
        ("with the %s formatter, closed after %d :redraw!, "):format(formatter.name, redraw_count)
      local file_window = open_jsonl_file({ '{"id":1}' }, 1)
      forget_errors_and_messages()

      with_a_copy_beside_an_unloadable_formatter(
        formatter,
        ---@param load_error string
        function(load_error)
          local preview_window = open_preview()

          wait_for_preview_lines(preview_window, { load_error })
          assert_eq(
            title_in_winbar(preview_window),
            "record 1 of 1 · 8 B · formatting failed",
            moment .. "title:"
          )

          if redraw_count > 0 then
            -- `:redraw!` draws the entire screen again, where a plain
            -- `:redraw` draws only pending updates (`:help :redraw`), none
            -- after the first.
            for _ = 1, redraw_count do
              vim.cmd("redraw!")
            end
            assert_redraws_raised_nothing_or_printed()
          end

          type_keys("<leader>jr")

          assert_deep_eq(
            vim.fn.winlayout(),
            { "leaf", file_window },
            moment .. "after the second <leader>jr, layout:"
          )
        end
      )
      assert_nothing_raised_or_printed()
    end
  end
end)

--- Asserts that the formatter gives each line of `error_lines`, the error a
--- formatter raised, a span, since text with no span would be uncoloured
--- whether the error were marked or not, and then, as
--- `assert_lines_shown_uncoloured` does, that the preview shows them drawn in
--- no colour.
---@param preview_window integer
---@param error_lines string[]
---@param what string the error and its record, for the failure message
local function assert_formatter_error_shown_uncoloured(preview_window, error_lines, what)
  for _, line in ipairs(error_lines) do
    _H.assert_true(
      #json_formatter.spans(line) > 0,
      ("%s, the formatter gives the error's line %q a span:"):format(what, line)
    )
  end
  assert_lines_shown_uncoloured(preview_window, error_lines, what)
end

test('a formatter failure\'s error is not coloured: beside an unedited copy of the record preview, a formatter that raises in the worker thread with the error `"key": 12`, or with `"key": 12`, `"quoted" text` and `12` on three lines, text the formatter itself gives spans to, makes that error the preview\'s body under a title ending in `· formatting failed`, and after a redraw no character of it is drawn in a colour, none with any of the five highlight groups, on every line; a record that formatter formats, moved to afterwards, is drawn in its colours; nothing is raised or printed, and <leader>jr still closes the preview', function()
  local records = { '{"fails":1}', '{"fails":2}', '{"name":"second","id":2,"ok":true}' }
  -- The lines of the error the formatter raises, by record number.
  ---@type string[][]
  local error_lines = {
    { '"key": 12' },
    { '"key": 12', '"quoted" text', "12" },
  }
  local file_window = open_jsonl_file(records, 1)
  forget_errors_and_messages()

  with_a_copy_of_the_record_preview_behind_the_key({
    "local real_format = json_formatter.format",
    -- `vim.inspect` writes a newline in a string as `\n`, so the table is
    -- one line of Lua; `%q` would write a line break, which `writefile()`
    -- turns into a NUL inside a list item (`:help writefile()`).
    "local error_of_text = " .. vim.inspect({
      [records[1]] = table.concat(error_lines[1], "\n"),
      [records[2]] = table.concat(error_lines[2], "\n"),
    }, { newline = " ", indent = "" }),
    "json_formatter.format = function(text, limits)",
    -- Level 0 adds no position to the error (`:help error()`).
    "  if error_of_text[text] then error(error_of_text[text], 0) end",
    "  return real_format(text, limits)",
    "end",
  }, function()
    local preview_window = open_preview()

    for record_number, lines in ipairs(error_lines) do
      if record_number > 1 then
        move_in_the_file("j")
      end
      assert_formatter_error_shown_uncoloured(preview_window, lines, ("record %d, the error"):format(record_number))
      assert_eq(
        title_in_winbar(preview_window),
        ("record %d of 3 · 11 B · formatting failed"):format(record_number),
        ("record %d, title:"):format(record_number)
      )
    end

    move_in_the_file("j")
    assert_deep_eq(coloured_in_the_first_redraw_of(preview_window, formatted_lines(records[3])), {
      'line 2: "name" in JsonlRecordKey',
      'line 2: "second" in JsonlRecordString',
      'line 3: "id" in JsonlRecordKey',
      "line 3: 2 in JsonlRecordNumber",
      'line 4: "ok" in JsonlRecordKey',
      "line 4: true in JsonlRecordLiteral",
    }, "coloured text of record 3, formatted by that formatter:")

    type_keys("<leader>jr")

    assert_deep_eq(vim.fn.winlayout(), { "leaf", file_window }, "after the second <leader>jr, layout:")
  end)
  assert_redraws_raised_nothing_or_printed()
end)

test("a formatter failure in the full form is reported as a failure: beside an unedited copy of the record preview, a formatter that formats when given limits and raises when given none shows the second record of the fixture file in the trimmed form, after <leader>jR the error it raised, `\"key\": 12`, `\"quoted\" text` and `12` on three lines, drawn in no colour, under exactly `record 2 of 3 · 3 KB · formatting failed`, with no `· full` and no `· not valid JSON`, and after <leader>jR again the trimmed form; a formatter file that is missing or does not compile makes a preview <leader>jR opens show the error loading it under exactly `record 2 of 3 · 3 KB · formatting failed`; nothing is raised or printed, and <leader>jr still closes the preview", function()
  local trimmed_lines_of_record = forms_of_the_fixture_record()
  local trimmed_title = "record 2 of 3 · 3 KB · trimmed in 2 places"
  local failed_title = "record 2 of 3 · 3 KB · formatting failed"
  -- The lines of the error the formatter raises when given no limits.
  ---@type string[]
  local error_lines = { '"key": 12', '"quoted" text', "12" }
  local file_window = open_jsonl_file(_J.FIXTURE_FILE_RECORDS, 2)
  forget_errors_and_messages()

  -- The full form is the formatter given no limits; the stand-in can tell
  -- the forms apart by its arguments only, since the worker thread has no
  -- access to this one's globals (`:help lua-loop-threading`).
  with_a_copy_of_the_record_preview_behind_the_key({
    "local real_format = json_formatter.format",
    "json_formatter.format = function(text, limits)",
    -- Level 0 adds no position to the error (`:help error()`); `vim.inspect`
    -- writes a newline in a string as `\n`, so this is one line of Lua.
    "  if limits == nil then error(" .. vim.inspect(table.concat(error_lines, "\n")) .. ", 0) end",
    "  return real_format(text, limits)",
    "end",
  }, function()
    local preview_window = open_preview()

    wait_for_preview_lines(preview_window, trimmed_lines_of_record, nil, "opened,")
    assert_eq(title_in_winbar(preview_window), trimmed_title, "opened, title:")

    type_keys("<leader>jR")

    assert_formatter_error_shown_uncoloured(preview_window, error_lines, "after <leader>jR, the error")
    assert_eq(title_in_winbar(preview_window), failed_title, "after <leader>jR, title:")

    _J.press_full_record_key_and_wait_for(preview_window, trimmed_lines_of_record)
    assert_eq(title_in_winbar(preview_window), trimmed_title, "after <leader>jR again, title:")

    type_keys("<leader>jr")

    assert_deep_eq(vim.fn.winlayout(), { "leaf", file_window }, "after the second <leader>jr, layout:")
  end)
  assert_redraws_raised_nothing_or_printed()

  for _, formatter in ipairs(unloadable_formatters) do
    local moment = ("with the %s formatter, opened by <leader>jR,"):format(formatter.name)
    file_window = open_jsonl_file(_J.FIXTURE_FILE_RECORDS, 2)
    forget_errors_and_messages()

    with_a_copy_beside_an_unloadable_formatter(
      formatter,
      ---@param load_error string
      function(load_error)
        local preview_window = _J.open_preview_in_full_form()

        wait_for_preview_lines(preview_window, { load_error }, nil, moment)
        assert_eq(title_in_winbar(preview_window), failed_title, moment .. " title:")

        type_keys("<leader>jr")

        assert_deep_eq(vim.fn.winlayout(), { "leaf", file_window }, moment .. " after <leader>jr, layout:")
      end
    )
    assert_nothing_raised_or_printed()
  end
end)

_H.finish()
