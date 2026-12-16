-- Spec for andrew.jsonl.json_formatter: the JSON text of one record as
-- indented lines, and one of those lines as the spans that colour it, for
-- the record preview.
--
-- WHAT THIS IS GUARDING
--
-- 1. A flat object is laid out one member per line: the opening brace on a
--    line of its own, each member indented two spaces and written as the key,
--    a colon, one space and the value, and the closing brace on a line of its
--    own with no indentation.
-- 2. Every member line ends in a comma except the last, so an object with one
--    member has no comma at all.
-- 3. The lines come back as a list of strings, in order, ready to be buffer
--    lines.
-- 4. Every level of nesting adds two spaces of indentation, and an array puts
--    each item on its own line, one level deeper than the line holding its
--    opening bracket, as an object does each member.
-- 5. An object or array that is a member's value opens on the member's line,
--    after the colon and space.
-- 6. A closing brace or bracket is on a line of its own, at the indentation
--    of the line that opened it, and ends in a comma when a sibling follows
--    it; the last one has none.
-- 7. An empty object or array is written `{}` or `[]` on the line where it
--    occurs (the whole record, a member's value or an item of an array),
--    whatever whitespace the input has between its brackets.
-- 8. An empty object or array adds no level of indentation: the lines after
--    it are as deep as they would be without it.
-- 9. A record may be any JSON value. An array that is the whole record is
--    laid out like any other array, its brackets at no indentation; a string,
--    a number, true, false or null that is the whole record is one line
--    holding exactly that value.
-- 10. The input's whitespace does not shape the lines: spaces, tabs, line
--     feeds and carriage-return line feeds between the tokens of a record,
--     or before and after the whole record, whatever value it holds, give
--     the same lines as the record written with none. So the formatter's own
--     lines, joined with line breaks, format to the same lines again.
-- 11. Whitespace inside a string is part of the string and is kept exactly,
--     leading, trailing and repeated spaces alike; no line ends in
--     whitespace.
-- 12. A blank record (empty text, or only spaces, tabs, line feeds and
--     carriage returns) formats to no lines: an empty list, not a list
--     holding one empty line, and formatting it does not raise.
-- 13. Braces, brackets, commas and colons inside a string are part of the
--     string, whether it is a member's value, an item of an array or a
--     key: it stays one string on one line and adds no line break, no
--     indentation and no space, and the lines after it are as deep as
--     after plain text.
-- 14. A string ends at the first quote that is not part of an escape: the
--     byte after a backslash belongs to the escape, so an escaped quote
--     does not end it and an escaped backslash before a quote does not stop
--     that quote from ending it. This holds for a member's value and a key
--     alike, and the lines after such a string are as deep as after plain
--     text.
-- 15. Members keep the order the record has them, at every level of
--     nesting, and every number, true, false and null is copied exactly as
--     written: an exponent and its case, trailing zeros, every digit of a
--     long integer and the sign of -0 are kept, and a string that looks
--     like a number, true, false or null keeps its quotes.
-- 16. What is between a string's quotes is copied byte for byte, whether
--     it is the whole record, a member's value, an item of an array or a
--     key: an escape (`\n`, `\t`, `\/`, `\b`, `\f`, `\r`, a `\u` escape and
--     the two `\u` escapes of a surrogate pair) stays the escape the record
--     wrote, multi-byte characters written directly keep their bytes, and
--     the empty string stays `""`. Nothing is unescaped, re-escaped or
--     normalised, so a string has as many bytes in the lines as in the
--     record.
-- 17. Text that is not valid JSON (closing brackets with nothing open, a
--     record cut off after a colon or inside a string, plain words, a lone
--     backslash at the end of a string, a comma or colon alone, a raw line
--     break inside a string or between words) returns a list of strings
--     without raising and without looping, and none of those strings holds
--     a line feed or a carriage return, so they can be buffer lines.
-- 18. For a varied set of valid records (deep nesting, a long array, empty
--     objects and arrays at several depths, strings full of structural
--     characters and escapes, multi-byte text, every kind of number, true,
--     false and null, records that are not objects, and one record written
--     both compactly and with irregular whitespace), the lines the
--     formatter returns with no limits, joined with line feeds, are JSON the
--     built-in decoder accepts and decode to the same value as the record.
-- 19. The formatter is one file that needs only the Lua standard library, as
--     the record preview's worker thread requires. Loaded by path in a
--     worker thread, where `require` can load no module of this config, it
--     formats a nested record to the same lines as on the main thread and
--     hands them back as plain data, a list of strings. Loaded by path where
--     the editor's global `vim` is absent, or where `require` can load no
--     module at all, it formats a record to the expected lines. A worker
--     thread that raises or never finishes is reported as a failure of the
--     case, within a time limit, never as a hang.
-- 20. The formatter never turns the text into a value: loading it by path
--     and formatting a small record, or a record of more than a megabyte
--     built here, makes no call to the built-in JSON decoder or encoder
--     (`vim.json.decode`, `vim.json.encode`). Counting replacements with the
--     real signatures stand in for the two only while the formatter loads
--     and runs, and the real ones are put back even when it raises. Only
--     calls are counted; no time is measured.
-- 21. Limits are one value holding two numbers, items per array and
--     characters per string, always given together: the module's type for
--     it, `JsonTrimLimits`, has both fields required. No case reads that
--     type; it is judged by reading the module and by lua_ls. With limits,
--     an array with more items than the items limit shows its first items,
--     in order, each laid out as it is without limits (an item that is an
--     object or array still spans its usual lines), the last of them
--     keeping its comma; then a marker line of its own, indented as the
--     items are and holding only `… N more items` (`… 1 more item` for
--     one, point 35); then the closing bracket where it always is, with
--     its comma when a sibling follows.
--     An array with fewer items than the limit (two, one or none), whether
--     it is the whole record, a member's value or an item of another
--     array, comes out as it does without limits. The cases use small
--     limits, 3 items and 10 characters, so the expected lines stay
--     readable.
-- 22. With the same small limits, a string with more characters than the
--     characters limit, whether it is the whole record or the last
--     member's value, shows its first characters between quotes, the
--     closing one written although the record's closing quote is not
--     reached; then, on the same line, exactly two spaces and the marker
--     `… N more characters` (`… 1 more character` for one, point 35), N
--     being the characters left out, so the characters shown and N add up
--     to the string's characters as the record writes them. A cut string
--     stays on one line. A string with fewer characters than the limit
--     (nine, one or none), whether it is the whole record, a member's
--     value, an item of an array or a key, comes out as it does without
--     limits.
-- 23. With the same small limits, a cut string followed by a sibling, as a
--     member's value or as an item of an array, keeps its comma where it
--     always is, directly after the closing quote with nothing between
--     them; then exactly two spaces and the marker, which is the last thing
--     on the line.
-- 24. With the same small limits, a cut string that is the last item a
--     cut array shows keeps its own marker at the end of its line, after
--     its comma, and the array's marker line follows on the next line:
--     two markers on two consecutive lines, one on each, neither replacing
--     the other. A cut string shown before other items of a cut array is
--     cut the same way, and the items after it are laid out as usual. A
--     long string among the items an array leaves out is not shown, so it
--     has no marker.
-- 25. With the same small limits, a key with more characters than the
--     characters limit is cut as a string is: its first characters
--     between quotes, then the colon, the space and the value as after
--     any key, and the key's marker at the end of the key's line, after
--     the line's comma if it has one. When the value is an object or
--     array, the key's line is the line that opens it, and the marker
--     follows the opening bracket; an empty one is shown whole on the
--     key's line, so the marker ends that line, after its comma if it
--     has one. Every cut string has its own marker:
--     on every line the markers are as many as the strings cut on it, so
--     a line whose key and string value are both cut carries two, the
--     key's first, each after two spaces, and the record reports two
--     trimmed places.
-- 26. With the same small limits, an array is cut only when it has more
--     items than the items limit. One with exactly as many, whether it is
--     the whole record, a member's value or an item of another array, is
--     shown whole, with no marker, as it is without limits; one item more
--     is enough to cut it after the limit's items, with a marker line for
--     the one left out. No marker states that zero items were left out.
-- 27. With the same small limits, a string is cut only when it has more
--     characters than the characters limit. One with exactly as many,
--     whether it is the whole record, a member's value, an item of an
--     array or a key, is shown whole, with no marker, as it is without
--     limits; one character more is enough to cut it after the limit's
--     characters, closed with a quote, with a marker for the one left
--     out. No marker states that zero characters were left out.
-- 28. With the same small limits, an array nested inside a shown item,
--     directly or under any number of objects and arrays, three levels of
--     nesting included, is cut by the same rule: it shows its own first
--     items and gets its own marker line, indented as its own items are.
--     Each array is counted by itself: the items of an inner array, shown
--     or left out, do not use up the outer array's items, and after an
--     inner array closes the outer one goes on counting where it was, so
--     a long inner array does not shorten it. The two records the issue
--     names are compared with their exact lines, `… 1 more item` included.
-- 29. With the same small limits, an object is never cut, however many
--     members it has: whether it is the whole record, a member's value or
--     an item of an array, shown in a cut array or not, it shows every
--     member, as it does without limits, and no object gets a marker line.
--     An object's members are not items of the array holding it: an array
--     of three items whose first is an object of four members is not cut.
-- 30. With the same small limits, the marker of a cut array counts each
--     item it leaves out once, whatever the item holds: a number, a
--     string, or an object or array with any nesting inside it, an empty
--     one included. Brackets, braces and commas inside a hidden string are
--     part of the string; an escaped quote does not end it, and an escaped
--     backslash before its closing quote does not keep it open, so the
--     items after it are still counted. The commas between the members of
--     a hidden object, like those between the items of a hidden array, at
--     any depth, are not items of the cut array, and a closing brace inside
--     a string does not close the object holding it. Whitespace between
--     hidden items changes nothing. The items shown plus the count in the
--     marker equal the array's items as the built-in decoder counts them.
--     After the marker line come the cut array's own closing bracket, with
--     its comma when a sibling follows, and the siblings, laid out as
--     usual.
-- 31. The items a cut array leaves out are only passed over, to count them
--     and find the array's end: no lines, pieces or copies of them are
--     made. With the same small limits, a record whose array hides 100,000
--     items, each an object of three members holding a nested array and a
--     long string, allocates at most 64 KB more than the same record hiding
--     one item, while formatting it whole allocates more than a thousand
--     times that bound. The two give the same lines apart from the count in
--     the marker, `… 1 more item` against `… 100,000 more items`, and
--     report as many trimmed places: a long hidden string is neither cut
--     nor copied. The heap growth is measured with the garbage collector
--     stopped and the JIT off, and the collector is restarted even when
--     what is measured raises. Only allocation is checked; no time is
--     measured.
-- 32. With the same small limits, a string's characters are those of the
--     JSON text as written: an escape counts as the characters it is
--     written with (`\n` and `\"` two, `\u00e9` six). A cut is never made
--     inside an escape: when the limit falls inside one the whole escape
--     is shown, so the shown part can exceed the limit by the rest of that
--     escape, and an escape ending exactly at the limit is shown with the
--     cut after it. The marker counts the escapes left out as written. A
--     string whose last escape, kept whole, uses up the rest of it is
--     shown whole, with no marker and no trimmed place. The shown part
--     never ends in a backslash that would escape its closing quote. Each
--     string is checked as the whole record and as a member's value, and
--     its length in bytes is counted by hand.
-- 33. With the same small limits, a character written directly in the
--     record counts as one character, however many bytes it has: two,
--     three or four. The limit and the count in the marker are both in
--     characters: a cut string shows exactly ten characters whatever their
--     bytes, a character of more bytes is shown or left out whole, and a
--     string of ten two-byte characters is shown whole, with no marker. A
--     cut never falls between the bytes of one character, so the shown
--     part is valid UTF-8. Each string is checked as the whole record and
--     as a member's value, and its length in bytes is counted by hand.
-- 34. With the same small limits, the count in a marker, of items left out
--     or of characters, is written in digits grouped in threes from the
--     right with commas: `… 999 more items`, `… 1,000 more items`,
--     `… 1,001 more items`, `… 1,000,000 more items`,
--     `… 12,345,678 more items` and `… 37,907 more characters`. A count
--     below a thousand has no comma, and one whose digits are a multiple
--     of three (`100`, `100,000`) starts with none, in either kind of
--     marker. The large arrays are built of single-digit items, and a
--     failure names the count, not the record.
-- 35. With the same small limits, a marker reads as a sentence: a count
--     of exactly one takes the singular, `… 1 more item` for one item left
--     out and `… 1 more character` for one character, in every place an
--     array or a string is cut. Every other count takes the plural:
--     `… 2 more items`, `… 2 more characters`, and `… 1,001 more items`
--     and `… 1,001 more characters`, whose last digit is a one.
-- 36. Besides its lines, which stay the first thing it returns, the
--     formatter returns the trimmed places of the whole record as a plain
--     whole number: one for each cut array and one for each cut string,
--     keys included, so with the same small limits `[1,2,3,4,5]` reports
--     1, and `[[1,2,3,4,5],[1,2],3,4]` and
--     `["a","b","0123456789abcdef","d","e"]` report 2. A long string or
--     a long array among the hidden items was never cut and is not
--     counted: `[1,2,3,"0123456789abcdef",[1,2,3,4,5]]` reports 1. The
--     count always equals the markers in the lines, three and four places
--     included, each marker counted by its `…`, in records whose strings
--     hold none. A record with nothing long reports 0 with the small
--     limits, any record reports 0 without limits, and a blank record
--     reports 0 and no lines with either.
-- 37. With the same small limits, a surrogate pair written as two `\u`
--     escapes in a row, a high surrogate (`\ud800` to `\udbff`) directly
--     followed by a low one (`\udc00` to `\udfff`), is one escape of
--     twelve characters, its hexadecimal digits in upper or lower case: a
--     cut never falls between its two escapes, whether the limit falls
--     inside either half or exactly between them, and a pair that reaches
--     the end of the string leaves nothing out, so the string is shown
--     whole, with no marker and no trimmed place. A high surrogate not
--     directly followed by a low one is an ordinary escape of six, even
--     with a pair later in the string, and so is each of two escapes in a
--     row that are not a pair. The shown part is never more than eleven
--     characters longer than the limit, and the shown part and the
--     marker's count add up to the whole string. Each string is checked as
--     the whole record and as a member's value, and its length in bytes is
--     counted by hand.
-- 38. A marker cannot be taken for data: every marker begins with `…` and
--     one space, and in the lines the formatter returns `…` stands outside
--     a string only as the start of a marker; a `…` the record holds is
--     inside a string and stays data. Strings are told apart in a line as
--     point 14 says, and the case that tells them apart is checked first
--     on lines written here. With the same small limits, for point 18's
--     records, the records of point 36 cut in several places, and records
--     whose strings hold `…` (shown, in a key, in a cut string before and
--     after the cut, among the hidden items, reading like a marker, next to
--     an escaped quote or backslash), the `…` outside strings are as many
--     as the trimmed places, each followed by one space and a digit; a `…`
--     a string holds is kept inside a string when shown and is in no line
--     when cut off or hidden; an array's marker line begins, after its
--     indentation, with `…`, and every line that begins with `…` is one;
--     and a trimmed record's lines, joined with line feeds, are rejected
--     by the built-in decoder: where something was cut, the lines are no
--     longer JSON. Without limits, no line of the same records has `…`
--     outside a string. `["a…b","…",3,4]` is compared with its exact
--     lines.
-- 39. There is one rule and no size at which trimming switches on, so a
--     record with nothing long is never altered. With the same small
--     limits, a record whose every array and string, keys included, is
--     within the limits gives exactly the lines it gives without limits
--     and reports no trimmed places: records of every shape (deep nesting,
--     empty objects and arrays, objects with more members than the items
--     limit, escapes, multi-byte characters, every kind of number, true,
--     false and null, records that are not objects), and records with an
--     array of exactly the items limit or a string of exactly the
--     characters limit. With limits far larger than any of its records,
--     which each record's length in bytes shows, point 18's varied set
--     formats to its lines without limits and reports no trimmed places.
--     A blank record gives no lines either way (point 36).
-- 40. Without limits nothing is cut, however long: limits apply only
--     when the caller passes them, and the formatter never falls back to
--     the default limits. Without limits, an array of 10,000 items that
--     is the whole record gives its 10,002 lines, one per item and its two
--     brackets, none of them a marker, and reports no trimmed places; a
--     string of 50,000 characters that is the whole record gives one line
--     holding all of it, and no trimmed places; and a record with an array
--     of one item more than the default items limit and a string of one
--     character more than the default characters limit gives lines that,
--     joined with line feeds, the built-in decoder accepts and decodes to
--     the same value as the record. Passing no limits and passing nil give
--     the same lines and the same trimmed places, for those records and
--     for short ones. The array of 10,000 items and the string of 50,000
--     characters are named in a failure, never printed: every line is
--     compared, and a failure shows only how many lines each side has,
--     which line is the first that differs, and about 60 bytes of each
--     version of it, around the first byte that differs.
-- 41. The formatter owns one default set of limits, exposed by name: 20
--     items per array and 2,000 characters per string. One case holds
--     those numbers: it checks the value as a constant, then passes it as
--     it is on the PRD's own figures, an array of 9,999 items that shows
--     its first 20 and a marker line for 9,979 left out, and a string of
--     39,907 characters that shows its first 2,000 and a marker for
--     37,907 left out, one trimmed place each. Passed as it is, the value
--     leaves an array of exactly its items and a string of exactly its
--     characters as they are without limits, with no trimmed places, and
--     formatting leaves it holding the numbers it held when the spec
--     loaded it, through every case that passes it. Every other case
--     passes its own limits or none, so changing a default means updating
--     that one case: the cases of this point that do not hold the numbers,
--     and point 40's record longer than the default limits, are built
--     from the value and follow it. Their long records are named in a
--     failure and compared as point 40's are, never printed.
-- 42. Point 17's guarantee holds with limits too, on the paths trimming
--     adds: passing over hidden items and choosing where to cut a string.
--     With the small limits, every text of point 17 returns a list of
--     strings and a count of trimmed places that is a number, without
--     raising and without looping, and none of the strings holds a line
--     feed or a carriage return. So do texts that break inside those
--     paths: an array longer than the limit that never closes, ends in a
--     comma, has a comma before its bracket or a closer of the wrong kind
--     among its hidden items; a string longer than the limit that never
--     closes, whose cut meets a backslash or a `\u` escape cut off by the
--     end of the text, with a `\u` escape of too few digits before its
--     closing quote, or with bytes that are not UTF-8 at the cut; and a
--     raw line break inside a hidden item, between hidden items, and in
--     the shown or the hidden part of a cut string. Point 17's own cases
--     check the count's type as well, and give the formatter the text
--     alone, with no second argument.
-- 43. Trimming works by path inside a worker thread, the one call the
--     record preview makes. Loaded by path in a worker thread, where
--     `require` can load no module of this config, the formatter formats
--     point 40's record longer than the default limits with the default
--     limits read from the formatter loaded there, and hands back plain
--     data, a list of strings and a number of trimmed places, equal to
--     what the same call gives on the main thread. Loaded by path where
--     the editor's global `vim` is absent, it trims the same record to the
--     same lines and trimmed places. A worker thread that raises or never
--     finishes is a failure of the case within point 19's time limit,
--     never a hang.
-- 44. The formatter has a second operation, classification: given one line
--     it produced, and nothing else, it returns the parts of that line
--     worth colouring, its spans, as a list in the order they occur on the
--     line. A span is a start column, an end column and a kind, and holds
--     nothing else: the module's type for it, `JsonSpan`, has all three
--     fields required. No case reads that type; it is judged by reading
--     the module and by lua_ls. Columns are byte offsets counted from
--     zero, the end exclusive, and a span is written here as kind
--     start–end. A member line whose value is a string, `  "name": "ada"`,
--     has exactly two spans, key 2–8 then string 10–15, each holding its
--     quotes; the same line ending in the line's comma has the same two
--     spans. The indentation, the colon, the space after it and the comma
--     are in no span. The first two cases compare the whole list of the
--     line's spans with the expected one; the third compares the text
--     each span holds, and the text before, between and after the spans,
--     with the expected text. A failure names the line.
-- 45. A number is one span of kind number wherever the formatter puts
--     one, and the span is the number as written and nothing else: not
--     the indentation, not the line's comma. A member line whose value is
--     a number, `  "n": 42`, has exactly two spans, key 2–5 then number
--     7–9, and the same line ending in the line's comma has the same two;
--     an item of an array, `  7`, has exactly one span, number 2–3, with
--     its comma or without; a number that is the whole record, `42`, has
--     exactly one span, number 0–2. Each case compares the whole list of
--     the line's spans with the expected one, and a failure names the
--     line.
-- 46. `true`, `false` and `null` are each one span of kind literal
--     wherever the formatter puts one, one kind for all three, and the
--     span is the word and nothing else: not the indentation, not the
--     line's comma. A member line whose value is one of them has exactly
--     two spans: `  "b": true,` key 2–5 then literal 7–11, `  "b": false`
--     key 2–5 then literal 7–12, `  "b": null` key 2–5 then literal 7–11;
--     an item of an array, `  true` or `  null,`, has exactly one span,
--     literal 2–6; a literal that is the whole record has exactly one
--     span, `null` literal 0–4 and `false` literal 0–5. Each case compares
--     the whole list of the line's spans with the expected one, and a
--     failure names the line.
-- 47. A string is a key exactly when it is followed directly by a colon,
--     so a string that is not, an item of an array or the whole record,
--     is one span of kind string and the line has no key span. The span
--     holds the string's quotes and not the line's comma: `  "item",`
--     has exactly one span, string 2–8, and `  "item"` the same one; a
--     string that is the whole record, `"whole"`, has exactly one span,
--     string 0–7. Each case compares the whole list of the line's spans
--     with the expected one, and a failure names the line.
-- 48. A line holding only brackets or braces has no spans: punctuation
--     stays quiet. An opening or closing bracket or brace alone, `{`,
--     `[`, `}` or `]`; a closing one that ends in the line's comma, `},`
--     or `],`; an empty object or array, `{}` or `[]`, with the line's
--     comma or without; and the same lines indented, `    }`, `  ],`,
--     `  {` and `    [],`, each return an empty list, what a caller gets
--     for any line with nothing to colour: a list with no elements, not
--     nil. Each case compares the whole list of the line's spans with the
--     empty list, which nil or a list holding any span fails, and a
--     failure names the line.
-- 49. A member line whose value is an object or array has only its key
--     span: the object or array opens on the member's line (point 5),
--     and the opening brace or bracket after the colon stays quiet, as
--     a line holding only brackets or braces does (point 48).
--     `  "a": {` and `  "a": [` each have exactly one span, key 2–5; so
--     do a member line whose value is an empty object or array,
--     `  "a": {}` and `  "a": []`, and the same lines ending in the
--     line's comma, `  "a": {},` and `  "a": [],`. No brace, bracket or
--     comma on those lines is in a span. Each case compares the whole
--     list of the line's spans with the expected one, which a span over
--     any of them fails, and a failure names the line.
-- 50. A blank line has no spans. A caller classifies whatever lines are
--     on screen, so a redraw must never fail on a blank one. The empty
--     line, a line of only spaces (one, two or four of them) and a line
--     holding a tab (alone, doubled, after a space, before spaces,
--     between spaces, or spaces and tabs in turn) each return an empty
--     list: a list with no elements, not nil. Classifying any of them
--     does not raise. Each case compares the whole list of the line's
--     spans with the empty list, which nil or a list holding any span
--     fails, and a failure names the line; one more classifies every
--     blank line inside `pcall`, so that a raise names the line too.
-- 51. Indentation is in no span, and it changes nothing about a line's
--     spans but where they are: the same line one level deeper, two more
--     spaces (point 4), has the same kinds, each span moved right by
--     exactly the bytes of indentation added, so a caller can take a
--     start column as it is at any depth of nesting. `    "name": "ada",`,
--     two levels deep, has exactly two spans, key 4–10 then string 12–17;
--     `          "name": "ada",`, five levels deep, key 10–16 then string
--     18–23. Point 44's member line written at each depth from one to
--     ten, with the line's comma or without, has the spans of depth one,
--     key 2–8 then string 10–15, each start and end moved right by two
--     bytes for every level below the first, and on each of those lines
--     no span starts before the first byte that is not a space. Each case
--     compares the whole list of the line's spans with the expected one,
--     or each span's start with the line's first byte that is not a space,
--     and a failure names the line.
-- 52. An array's marker line, the line of its own a cut array gets
--     (point 21), is exactly one span of kind trimmed. The span starts at
--     the `…`, not at the indentation, and runs to the end of the line, so
--     the count and the words are in it and the digits of the count are no
--     number span: `    … 2 more items` has exactly one span, trimmed
--     4–20, `  … 2 more items` trimmed 2–18 and `  … 1 more item` trimmed
--     2–17. `…` is three bytes, so the marker `… 2 more items`, 14
--     characters, is 16 bytes long. The first three cases compare the
--     whole list of the line's spans with the expected one, which a number
--     span or a span of any other kind fails; the fourth checks, on
--     `      … 2 more items`, three levels deep, `  … 12 more items`, a
--     count of two digits, and `    … 1 more item`, that the one span is
--     of kind trimmed, ends at the line's byte length and holds the whole
--     marker, and that only the indentation is before it. A failure names
--     the line.
-- 53. A cut string and its marker (point 22) are two spans on one line,
--     so the shown text and the note about the rest look different:
--     the string, of kind string, from its opening quote to the closing
--     quote the formatter writes, and the marker, of kind trimmed, from
--     its `…` to the end of the line. The line's comma, when it has one
--     (point 23), and the two spaces before the marker are in neither
--     span. This holds wherever a string can be cut: a member's value,
--     `  "t": "0123456789",  … 3 more characters`, has exactly three
--     spans, key 2–5, string 7–19 then trimmed 22–43, and the same line
--     without the line's comma key 2–5, string 7–19 then trimmed 21–42;
--     an item of an array, `  "0123456789",  … 3 more characters`, has
--     exactly two spans, string 2–14 then trimmed 17–38, and a last item,
--     `  "0123456789"  … 3 more characters`, string 2–14 then trimmed
--     16–37; the whole record, `"0123456789"  … 3 more characters`,
--     string 0–12 then trimmed 14–35. The first five cases compare the
--     whole list of the line's spans with the expected one; the sixth
--     compares, on each of those lines, the text each span holds, and the
--     text before, between and after the spans, with the expected text.
--     A failure names the line.
-- 54. A key is a string, so a long one is cut as a string is (point 25).
--     Where the value is a number, a literal or a short string, not itself
--     cut, the line has one marker and it is the key's, ending the line
--     after the value and the line's comma if it has one. On that line the
--     cut key is still a key, its closing quote followed directly by a
--     colon (point 47); the value keeps its own kind; and the marker is
--     one span of kind trimmed, from its `…` to the end of the line:
--     `  "0123456789": 1,  … 6 more characters` has exactly
--     three spans, key 2–14, number 16–17 then trimmed 20–41, and the same
--     line without the line's comma key 2–14, number 16–17 then trimmed
--     19–40; `  "0123456789": null  … 6 more characters` key 2–14,
--     literal 16–20 then trimmed 22–43; and
--     `  "0123456789": "v",  … 6 more characters` key 2–14, string 16–19
--     then trimmed 22–43. The first four cases compare the whole list of
--     the line's spans with the expected one; the fifth checks, on each of
--     those lines, that exactly one span is of kind trimmed, that it holds
--     the whole marker and that it ends at the line's byte length. A
--     failure names the line.
-- 55. Where a cut key's value is an object or array, the key's line is
--     the line that opens it, and the key's marker follows the opening
--     bracket; where the value is an empty one, shown whole on the key's
--     line, the marker follows `{}` or `[]` and the line's comma if it has
--     one (point 25). Either way the line has exactly two spans, the key
--     then the marker, one span of kind trimmed from its `…` to the end of
--     the line; the brackets, braces and comma between them stay quiet,
--     as on a member line that opens an object or array (point 49), and
--     so do the two spaces before the marker:
--     `  "0123456789": [  … 6 more characters` and
--     `  "0123456789": {  … 6 more characters` each have key 2–14 then
--     trimmed 19–40; `  "0123456789": {},  … 6 more characters` and
--     `  "0123456789": [],  … 6 more characters` key 2–14 then trimmed
--     21–42; `  "0123456789": []  … 6 more characters` and
--     `  "0123456789": {}  … 6 more characters` key 2–14 then trimmed
--     20–41. The first three cases compare the whole list of the line's
--     spans with the expected one, which a span over any bracket, brace or
--     comma fails; the fourth compares, on each of those lines, the text
--     each span holds, and the text before, between and after the spans,
--     with the expected text. A failure names the line.
-- 56. A line whose key and string value were both cut carries two
--     markers, the key's first, each after two spaces (point 25), and
--     each marker is a span of its own, of kind trimmed: the first from
--     its `…` to the end of its last word, the second from its `…` to the
--     end of the line. The line's comma, when it has one, and the two
--     spaces before each marker are in no span:
--     `  "0123456789": "0123456789",  … 6 more characters  … 3 more characters`
--     has exactly four spans, key 2–14, string 16–28, trimmed 31–52 then
--     trimmed 54–75, and the same line without the line's comma key 2–14,
--     string 16–28, trimmed 30–51 then trimmed 53–74. So a record's lines
--     hold one trimmed span per trimmed place:
--     `{"0123456789abcdef":"0123456789XYZ","b":2}`, formatted with the
--     small limits, reports two trimmed places, and its lines hold two
--     trimmed spans in all. A line with one marker still has one trimmed
--     span (points 52 to 55). The first two cases compare the whole list
--     of the line's spans with the expected one, which one span over both
--     markers fails; the third compares, on each of those lines, the text
--     each span holds, and the text before, between and after the spans,
--     with the expected text; the fourth counts the trimmed spans of the
--     record's lines against the trimmed places it reports. A failure
--     names the line, or the record.
-- 57. The count in a marker is grouped in threes with commas once it
--     reaches a thousand (point 34), so a marker can hold commas and
--     groups of digits, and nothing inside a marker is classified again:
--     the commas of the count are not the line's comma, its digits are no
--     number span, and the marker stays one span of kind trimmed from its
--     `…` to the end of the line.
--     An array's marker line, `    … 9,979 more items`, has exactly one
--     span, trimmed 4–24, and `  … 12,345,678 more items` trimmed 2–27;
--     a cut string's marker after a member's value,
--     `  "t": "0123456789",  … 37,907 more characters`, leaves the line's
--     comma in no span: exactly three spans, key 2–5, string 7–19 then
--     trimmed 22–48; and after a string that is the whole record,
--     `"0123456789"  … 37,907 more characters`, string 0–12 then trimmed
--     14–40. The first four cases compare the whole list of the line's
--     spans with the expected one, which a number span or a trimmed span
--     ending at a comma of the count fails; the fifth checks, on each of
--     those lines, that no span is of kind number, and compares the text
--     each span holds, and the text before, between and after the spans,
--     with the expected text. A failure names the line.
-- 58. Text inside a value is never taken for a key. A string is a key
--     only when its own closing quote is followed directly by a colon
--     (point 47), and a string ends at its own closing quote (point 14),
--     so a colon inside a string, or an escaped quote then a colon, `\":`,
--     makes no key and does not split the string. A member line whose
--     value holds a colon, `  "k": "a: b"`, has exactly two spans, key
--     2–5 then string 7–13, and one whose value holds an escaped quote
--     then a colon, `  "k": "x\": y",`, key 2–5 then string 7–15; an item
--     of an array holding a colon, `  "a: b",`, has exactly one span,
--     string 2–8, and one holding an escaped quote then a colon,
--     `  "x\": y"`, string 2–10, where a classifier that stopped at the
--     escaped quote would see a string followed by a colon and call it a
--     key; a string that is the whole record, `"a: b"`, string 0–6. A
--     backslash shown here is one byte of the line. The first five cases
--     compare the whole list of the line's spans with the expected one,
--     which a key span on a line with no member, or a string span that
--     ends at the colon or the escaped quote, fails; the sixth counts, on
--     each of those lines, the key spans, one on a member line and none on
--     the others, and compares the text each span holds, and the text
--     before, between and after the spans, with the expected text. A
--     failure names the line.
-- 59. Classification ends a string at its own closing quote as well
--     (point 14), a key and a value alike: the byte after a backslash
--     belongs to the escape, so an escaped quote does not end the span,
--     and an escaped backslash before a quote does not stop that quote
--     from ending it. Each span starts on the string's opening quote and
--     ends just after its closing quote, and the rest of the line is
--     classified from there. A member line whose value holds escaped
--     quotes and a comma, `  "k": "say \"hi\", ok",`, has exactly two
--     spans, key 2–5 then string 7–23; one whose value ends in an escaped
--     backslash, `  "k": "a\\",`, key 2–5 then string 7–12; one whose key
--     is an escaped backslash and whose value is an escaped backslash then
--     an escaped quote, `  "\\": "\\\""`, key 2–6 then string 8–14; and
--     one whose key holds two escaped quotes and a colon,
--     `  "k\": \"": "v"`, key 2–11 then string 13–16, where a classifier
--     that stopped at the first escaped quote would end the key there,
--     just before a colon. The line's comma, when it has one, is in no
--     span. A backslash shown here is one byte of the line. The first four
--     cases compare the whole list of the line's spans with the expected
--     one, which a span that ends at an escaped quote, or runs past the
--     quote after an escaped backslash, fails; the fifth compares, on each
--     of those lines, the text each span holds, and the text before,
--     between and after the spans, with the expected text. A failure names
--     the line.
-- 60. A marker is recognised by a `…` outside a string (point 38), so a
--     `…` the record holds, in a string value or a key, is data: it stays
--     part of that string's span and starts no trimmed span, even when
--     the string reads exactly like a marker. A member line whose value
--     holds `…`, `  "k": "a…b",`, has exactly two spans, key 2–5 then
--     string 7–14; an item of an array that reads like an array's marker
--     line, `  "… 3 more items",`, exactly one, string 2–20; a member line
--     whose key holds `…`, `  "a…": "b",`, key 2–8 then string 10–13; and
--     an item holding `…` after an escaped quote, `  "a\"…",`, exactly
--     one, string 2–10, where a classifier that stopped at the escaped
--     quote would take the `…` for a marker. None of these four lines has
--     a trimmed span. On a line that has both, a cut string whose shown
--     part holds a `…` and then its real marker, there is exactly one
--     trimmed span, and it is the real one:
--     `  "t": "a…bcdefgh",  … 3 more characters`, a string cut after nine
--     characters, has exactly three spans, key 2–5, string 7–20 then
--     trimmed 23–44. With the small limits, the lines of
--     `["a…b","…",3,4]` (point 38) hold one trimmed span in all, on the
--     line `  … 1 more item`, and its items `  "a…b",` and `  "…",` are
--     string 2–9 and string 2–7. `…` is three bytes, and a backslash shown
--     here is one byte of the line. The first five cases compare the whole
--     list of the line's spans with the expected one, which a trimmed span
--     starting at a `…` inside a string fails; the sixth formats the
--     record and lists the line of each trimmed span of its lines; the
--     seventh counts, on each of the first five lines, its trimmed spans,
--     none or one, and compares the text each span holds, and the text
--     before, between and after the spans, with the expected text. A
--     failure names the line, or the record.
-- 61. Brackets, braces and commas inside a string are part of the string,
--     on a classified line as in the lines themselves (point 13): they do
--     not end the string's span, they are not the line's punctuation, and
--     digits between them are no number span. The string is one span from
--     its opening quote to its own closing quote, and only a comma after
--     that quote is the line's. An item of an array holding brackets and
--     a comma, `  "[1,2]",`, has exactly one span, string 2–9, and one
--     holding a closing bracket, a comma and an opening bracket,
--     `  "],[",`, exactly one, string 2–7; a member line whose value holds
--     braces and a comma, `  "k": "{,}"`, has exactly two spans, key 2–5
--     then string 7–12, and one whose value is a closing brace,
--     `  "k": "}",`, key 2–5 then string 7–10. The first four cases
--     compare the whole list of the line's spans with the expected one,
--     which a string span that ends at a bracket, a brace or a comma
--     inside it, or a number span over its digits, fails; the fifth
--     checks, on each of those lines, that no span is of kind number, and
--     compares the text each span holds, and the text before, between and
--     after the spans, with the expected text. A failure names the line.
-- 62. What decides a value's kind is its quotes, not what is between
--     them, so a reader can tell `"1"` from `1` and `"null"` from `null`:
--     a quoted number, `true`, `false` or `null` is one span of kind
--     string, its quotes included, and the line has no number or literal
--     span. A member line whose value is a quoted number, `  "k": "1",`,
--     has exactly two spans, key 2–5 then string 7–10, and one whose
--     value is a quoted number with a sign, a fraction and an exponent,
--     `  "k": "-1.5e3"`, key 2–5 then string 7–15; an item of an array
--     that is a string reading like a literal, `  "null"` or `  "true",`,
--     has exactly one span, string 2–8; and a string reading like a
--     literal that is the whole record, `"false"`, exactly one, string
--     0–7. Without its quotes the same value keeps its own kind (points 45
--     and 46), so the two lines differ in that span: `  "k": 1,` is key
--     2–5 then number 7–8 where `  "k": "1",` is key 2–5 then string 7–10,
--     and `  null` is literal 2–6 where `  "null"` is string 2–8. The
--     first four cases compare the whole list of the line's spans with the
--     expected one, which a number or literal span over a quoted value, or
--     a string span without its quotes, fails; the fifth and sixth do the
--     same for an unquoted value and the same value quoted; the seventh
--     checks, on each of the first four cases' lines, that no span is of
--     kind number or literal, and compares the text each span holds, and
--     the text before, between and after the spans, with the expected
--     text. A failure names the line.
-- 63. A number is copied exactly as the record writes it (point 15), so a
--     number on a line can carry a minus sign, a decimal point, an
--     exponent in either case with its own sign, trailing zeros or more
--     digits than a float holds, and all of it is one span of kind number,
--     from the number's first byte to its last; as in point 45, the line's
--     comma is not in it. A member line whose value has a sign, a fraction
--     and an exponent with its own sign, `  "n": -1.5e+10`, has exactly
--     two spans, key 2–5 then number 7–15, and one whose value keeps a
--     trailing zero, `  "n": 18.40,`, key 2–5 then number 7–12; an item of
--     an array that is a number with an upper-case exponent with its own
--     sign, `  1E+2`, has exactly one span, number 2–6, one that is a
--     number with a fraction and a negative exponent, `  1.2e-3`, number
--     2–8, one that is minus zero, `  -0,`, number 2–4, and one that is an
--     integer of twenty digits, `  12345678901234567890,`, number 2–22. The
--     first six cases compare the whole list of the line's spans with the
--     expected one, which a number span that ends at a sign, a point or an
--     exponent, starts after the sign, or holds the line's comma, fails;
--     the seventh checks, on each of those lines, that exactly one span is
--     of kind number, and compares the text each span holds, and the text
--     before, between and after the spans, with the expected text. A
--     failure names the line.
-- 64. The shortest string there is, `""`, is one span of exactly two
--     bytes, its opening and its closing quote and nothing else, wherever
--     the formatter puts one: a member's value, an item of an array, the
--     whole record and a key. Its opening quote is not taken for its
--     closing one, so the span never comes out empty, and it ends at its
--     own closing quote (point 59), never reaching on to the next quote of
--     the line; an empty key is still a key, its closing quote followed
--     directly by a colon (point 47). A member line whose key and value
--     are both empty, `  "": ""`, has exactly two spans, key 2–4 then
--     string 6–8, and the same member followed by the line's comma,
--     `  "": "",`, the same two; an item of an array that is the empty
--     string, `  "",`, has exactly one span, string 2–4; and the empty
--     string that is the whole record, `""`, exactly one, string 0–2. The
--     first four cases compare the whole list of the line's spans with the
--     expected one, which an empty span, a span of one byte, a span that
--     runs on to the next quote or a missing key span fails; the fifth
--     checks, on each of those lines, that every span is two bytes long,
--     and compares the text each span holds, and the text before, between
--     and after the spans, with the expected text. A failure names the
--     line.
-- 65. Columns are byte offsets, the first byte of the line being 0 and
--     the end the byte after the token's last, exactly what Neovim's
--     highlight calls take, so a caller turns a span into a highlight
--     without knowing anything about JSON. Bytes and characters differ as
--     soon as a line holds a character of more than one byte, and every
--     marker starts with `…`, three bytes:
--     `  "é": "ü",  … 3 more characters` has exactly three spans, key 2–6,
--     string 8–12 then trimmed 15–36, where counting characters would give
--     key 2–5, string 7–10 then trimmed 13–32; and `  "日本": "✓😀",`,
--     whose characters are of three and four bytes, exactly two, key 2–10
--     then string 12–21, where counting characters would give key 2–6 then
--     string 8–12. On those lines and on the second without the line's
--     comma, the bytes from a span's start column up to, not including,
--     its end column are exactly its token, the key and the string with
--     their quotes and the marker from its `…` to its last letter, and the
--     end column minus the start column is the token's length in bytes:
--     the trimmed span is 21 bytes long although the marker has 19
--     characters. No span ends beyond the line's byte length, and on a
--     line that does not end in the line's comma the last span ends
--     exactly there. The editor's own byte-indexed text getter uses the
--     same convention: with those lines in a scratch buffer, asking it for
--     the text between a span's two columns returns the same token. The
--     check against the editor is the spec's; the formatter still makes
--     no editor call (point 19). The first two cases compare the whole
--     list of the line's spans with the expected one, which columns
--     counted in characters, columns counted from 1, or an end column on
--     the token's last byte instead of after it, fail; the third checks,
--     on each of the three lines, each span's length in bytes, and
--     compares the text each span holds, and the text before, between and
--     after the spans, with the expected text; the fourth checks the
--     trimmed span's length in bytes and its characters; the fifth puts
--     the three lines in a scratch buffer, counts each line's spans and
--     compares the text the editor returns between each span's columns
--     with the expected token; the sixth counts each line's spans and
--     checks each span's end against the line's byte length. A failure
--     names the line.
-- 66. The kinds are a closed list the formatter exposes by name,
--     `TOKEN_KINDS`, so a caller mapping each kind to a colour can check
--     that none goes uncoloured: one list holding exactly key, string,
--     number, literal and trimmed, each once. Punctuation and whitespace
--     have no kind. Every span classification returns is of a kind in that
--     list: the spec's helpers that read spans check each span's kind
--     against it first, so every case that goes through them checks it
--     too. No listed kind is never returned: for each kind in the list a
--     line classifies to one span of it, key and string on
--     `  "name": "ada"` (point 44), number on `  "n": 42` (point 45),
--     literal on `  "b": true,` (point 46) and trimmed on
--     `  … 2 more items` (point 52), and a kind added to the list with no
--     line there fails. The type the module gives a span's kind,
--     `JsonTokenKind`, names the same five, and the list is declared a
--     list of that type; no case reads the type, it is judged by reading
--     the module and by lua_ls. Classifying lines does not change the
--     list: after every span case before it, and after classifying each of
--     a handful of lines, it holds the same five names, in the same order,
--     it held when the spec loaded the formatter. The first case checks
--     that the value is a list and compares it, sorted, with the five
--     names, which a missing, extra or repeated name fails; the second
--     walks the list and counts the spans of each kind on its line; the
--     third compares the list with its copy as loaded. A failure names the
--     line, or the kind.
-- 67. Classification needs only the line's own text, and keeps nothing
--     behind: nothing is stored per line, so a record of any size costs
--     nothing to colour until its lines are shown, and then only the lines
--     on screen are asked about, in whatever order scrolling brings them.
--     What a line's spans are depends on that line's text alone: not on the
--     lines classified before it, not on whether this copy of the formatter
--     has formatted anything, not on an earlier answer.
--     `record_of_every_span_kind`, formatted with the small limits, gives
--     18 lines whose spans are of every kind, among them a line with two
--     markers, a cut string with its marker and an array's marker line.
--     Classifying each of its lines twice gives equal spans, and classifying
--     them in order, in reverse order, and each alone in a copy of the
--     formatter freshly loaded by path gives every line the same spans. A
--     freshly loaded copy that has formatted nothing classifies
--     `  "name": "ada"`, `  "n": 42`, `  "b": true,`,
--     `  "t": "0123456789",  … 3 more characters` and `    … 2 more items`
--     to the spans points 44, 45, 46, 53 and 52 give them. Classifying a
--     record's lines between two format calls on the same text changes
--     neither call's lines nor its trimmed places, 4 for that record; both
--     calls are made by a freshly loaded copy, so lines earlier cases
--     classified cannot have changed the first. Each call returns a new
--     list: changing a returned list, or a span in it, changes neither the
--     list the next call returned nor what a later call returns, on a line
--     with three spans, an array's marker line, a closing brace with the
--     line's comma and the empty line. Classifying 100,000 different lines
--     and dropping their spans leaves the heap within 64 KB of where it was,
--     both measured once collections stop shrinking it, since one collection
--     gives back only part of the buffers earlier cases grew. Measured:
--     about 5 KB, against about 49,000 KB for a cache keyed by line. Only
--     what is kept is checked; no time is measured. The first case compares
--     each line's spans with its spans classified again; the second compares
--     each line's spans in order and in reverse order with its spans from a
--     freshly loaded copy, and checks that the lines hold a span of every
--     kind the formatter lists; the third compares the whole list of each
--     line's spans with the expected one; the fourth compares both calls'
--     lines with the first call's lines as they were before classifying,
--     and each call's trimmed places with 4; the fifth compares the list
--     the next call returned, and the list a later call returns, with the
--     list as first returned; the sixth compares the heap's growth with the
--     bound. A failure names the line, or the record, or the lines
--     classified, the growth and the bound.
-- 68. A long line is classified as a short one is, without copying it, so
--     scrolling past a line holding a long string does not stutter.
--     Classification finds where a string ends by searching the line for
--     its closing quote, one escape at a time, and makes no copy of the
--     line or of any piece of it that grows with it. With the default
--     limits a line can hold a string of 2,000 characters and its marker:
--     a member line whose value is a string of 2,000 x followed by the
--     line's comma and `… 37,907 more characters` has exactly three
--     spans, key 2–5, string 7–2,009 then trimmed 2,012–2,038, the
--     string ending at its closing quote and the marker at the end of
--     the line; the line is written in the case, and no limits are
--     passed. A record shown whole can hold a far longer string: a
--     member line whose value is a string with a megabyte, 1,048,576
--     bytes, between its quotes, followed by the line's comma, of plain
--     characters or made only of `\n` escapes, 524,288 of them, has
--     exactly two spans, key 2–5 then string 7–1,048,585, from its
--     opening quote to just after its closing quote, and classifying it
--     allocates at most 64 KB more than classifying `  "t": "short",`.
--     Measured: about 0.5 KB for each of the three, the list and its
--     spans, where one copy of the line is 1,024 KB. The heap growth is
--     measured as point 31's is, and only allocation is checked; no time
--     is measured. The long lines are named in a failure, never printed,
--     and are classified without the spec's span helpers. The first case
--     checks the 2,000-character line's length in bytes and compares the
--     whole list of its spans with the expected one; the second checks
--     each megabyte line's length in bytes and compares the whole list of
--     its spans with the expected one, which a string span that ends at
--     an escape, at the end of the line or on the line's comma fails; the
--     third compares each megabyte line's heap growth with the short
--     line's and the bound. A failure names the line.
-- 69. A caller classifies whatever lines are on screen during a redraw,
--     and a redraw must never fail on odd text, so classification is safe
--     on a line of any shape, though only the formatter's own lines and
--     the lines of point 70 have spans this spec states. For any line it
--     returns, without raising and without looping, a list of spans a
--     caller can apply as they are: each starts at 0 or later, ends after
--     it starts and at or before the line's byte length, has a kind the
--     formatter lists (point 66), and starts at or after the end of the
--     span before it. A comma where a value would start, as in `,` alone,
--     `  ,` or `  "a": ,`, is punctuation and gives no span that ends
--     where it starts. This holds for lines written in the case: plain
--     words, a string that never closes, a key with nothing after its
--     colon, a colon or a comma alone, two strings in a row, a value
--     followed by more words, with or without a `…` among them, `}}}`, a
--     `…` alone, a lone backslash at the end of a string, lines of only
--     quotes and bytes that are not UTF-8; and for every line the
--     formatter returns for the texts of points 17 and 42,
--     `texts_of_point_17` and `texts_of_point_42`, with the small limits
--     and without. Which spans such a line gets is not stated here: no
--     case of this point compares them with expected spans, though point
--     70 states that a word that is not a number, `true`, `false` or
--     `null` gets none. Each line is classified inside `pcall` under point
--     17's instruction limit, so a raise or a loop is a failure that names
--     the line, and each text is formatted under the same limit with point
--     17's checks. The first case classifies the lines written in it; the
--     second formats each text and classifies every line it returns. A
--     failure names the line, or the text, whether the small limits were
--     given, and the line's number and text.
-- 70. Text that is not data is not dressed up as data: a word gets a span
--     only when it is one JSON can write where a value goes, a number as
--     JSON writes one (an optional minus, digits, an optional fraction, an
--     optional exponent) or exactly `true`, `false` or `null`, and any
--     other word gets none. The word is checked whole, up to the line's
--     comma, a space or the end of the line, and the rest of the line is
--     not: classification is still not a JSON tokeniser. So a line of
--     plain words, `hello world`, returns an empty list, as a line of
--     unexpected shape may (point 69); so does each of `nope`, `truthy,`,
--     `tru`, `nul`, `nullx`, `True` and `NULL`, which start like a
--     literal, hold one or are one in other letters; each of `1e`, `-`,
--     `1.`, `.5`, `+1`, `1x`, `0x10`, `NaN` and `Infinity`, which are not
--     numbers as JSON writes them; and a colon alone, `:`, or a comma
--     alone, `,`. A key before such a word keeps its span: `  "a": tru`
--     has exactly one span, key 2–5. Exactly `true`, `false` and `null`
--     are still literal spans (point 46), and every number of points 45
--     and 63 is still a number span; a number written with a leading
--     zero, such as `01`, is not pinned either way. The word is checked
--     where it lies in the line, as point 68 asks of a string, so a long
--     word costs no copy: a member line whose value is a number of
--     1,048,576 digits, `  "n": ` then the digits and the line's comma,
--     has exactly two spans, key 2–5 then number 7–1,048,583, and one
--     whose value is a word of 1,048,576 letters starting with `true`,
--     `  "w": ` then the word and the line's comma, has exactly one, key
--     2–5; classifying either allocates at most 64 KB more than
--     classifying `  "n": 42,`, its heap growth measured as point 68's
--     is. The long lines are named in a failure, never printed, and are
--     classified without the spec's span helpers. Each case compares the
--     whole list of the line's spans with the expected one, the empty list
--     for every line but the member lines, so nil or a list holding any
--     other span fails, and a failure names the line; the last also
--     compares each long line's heap growth with the short line's and the
--     bound.
-- 71. Classification, like formatting (point 19), needs only the Lua
--     standard library and makes no editor call, and what it returns is
--     plain data. Loaded by path where the editor's global `vim` is
--     absent, or where `require` can load no module at all, the formatter
--     classifies every line of `record_of_every_span_kind` (point 67),
--     formatted with the small limits by the spec's own copy, to the spans
--     that copy gives it, which are the spans written out for each of its
--     18 lines: among them the cut string and its marker
--     `  "t": "0123456789",  … 3 more characters` and the array's marker
--     line `    … 2 more items`, with the spans points 53 and 52 give
--     them. Between them those lines return a span of every kind the
--     formatter lists. What comes back for each line is a list with no
--     metatable of tables with no metatable, each holding exactly three
--     fields: a start column and an end column that are numbers and a
--     kind that is a string, one the formatter lists. No case classifies
--     in a worker thread: the record preview asks for spans while it
--     redraws, on the main thread, and only formatting runs in a worker
--     (point 43). Each case loads the formatter by path in its
--     environment, checks that the record's lines are the 18 expected,
--     that classifying each line does not raise, that each line's spans
--     are plain data, and compares them with the line's expected spans and
--     with the spans the spec's own copy gives the line, then looks among
--     the lines' spans for a span of every kind the formatter lists. A
--     failure names the environment and the line, or the kind, or, when
--     the record gives other than 18 lines, the environment and how many
--     it gives.
-- 72. What classification returns is tied to what the formatter produces,
--     not only to lines written here. A caller applies a line's spans one
--     after another, so on every line of a varied set of records,
--     `varied_records_to_classify`, formatted with the small limits and
--     without limits, the spans are in order, each inside the line and
--     none overlapping another, as point 69 asks of any line, and never
--     more than a line of the formatter can hold: at most one key span,
--     then at most one span that is a string, a number or a literal, then
--     at most two trimmed spans, so no line has more than four. The varied
--     set is point 38's records with the two shapes they lack, a cut key
--     before a number (point 25) and a cut string that is the last item a
--     cut array shows (point 24). With the small limits it holds a cut
--     string as a member's value,
--     `  "s": "a{b}[c],d:",  … 1 more character`, and as an item,
--     `    "0123456789",  … 1 more character`; a cut string that is the
--     last item a cut array shows,
--     `  "0123456789",  … 6 more characters`, then the cut array's marker
--     line, `  … 2 more items`; a cut key before a number,
--     `  "0123456789": 1,  … 6 more characters`, before an opening bracket,
--     `  "0123456789": [  … 6 more characters`, and before a cut string,
--     with a marker for each,
--     `  "0123…45678": "x…01234567"  … 4 more characters  … 3 more characters`;
--     and strings holding `…`, colons, escaped quotes and brackets, among
--     them `  "{k:v}": "\"q\", and"  … 3 more characters` and
--     `  "\"…\"",`. The first case finds each of those lines in the set's
--     lines, the lines of one shape one after another in one record; the
--     second checks each line's spans as point 69's cases do, inside
--     `pcall` under point 17's instruction limit; the third checks that no
--     span is of a kind that goes before the kind of the span before it,
--     and counts each line's spans of each kind against the most it may
--     hold. A failure names the shape and its lines, or the record,
--     whether the small limits were given, and the line's number and text.
-- 73. Classification finds the markers the formatter writes, and only
--     those. In the formatter's lines a `…` stands outside a string only
--     as the start of a marker, and those `…` are as many as the trimmed
--     places (point 38); classification agrees with both. On every line
--     of point 72's varied set, `varied_records_to_classify`, formatted
--     with the small limits and without limits, each `…` outside a
--     string, found as point 38 finds them, is the first bytes of a trimmed
--     span, each trimmed span begins with `…`, and the line has as many
--     trimmed spans as `…` outside strings; a `…` inside a string or a
--     key is in no trimmed span. With the small limits,
--     `  "0123…45678": "x…01234567"  … 4 more characters  … 3 more characters`
--     has `…` outside strings at columns 34 and 57 and trimmed 34–55 then
--     trimmed 57–78, and its `…` at columns 7 and 20, inside the key and
--     the string, are in neither. So each record of the set, formatted
--     with the small limits, holds as many trimmed spans in its lines as
--     the trimmed places it reports, a line with two markers included,
--     where one span over both would give one too few; and without
--     limits no line of the set has a trimmed span. `…` is three bytes.
--     The first case checks each line's `…` outside strings against its
--     trimmed spans; the second checks each `…` inside a string against
--     them; the third counts each record's trimmed spans against its
--     trimmed places; the fourth lists each line's trimmed spans, none,
--     without limits. The first three also check that the set holds what
--     they check. A failure names the record, whether the small limits
--     were given, and the line's number and text, with the column of the
--     `…`, the trimmed span, both counts or the line's trimmed spans, or
--     the record and both counts.
-- 74. What classification leaves out of its spans is only what has no
--     colour: punctuation and whitespace get no span (point 66), and every
--     other byte of a line the formatter produces is in one. So on every
--     line of point 72's varied set, `varied_records_to_classify`,
--     formatted with the small limits and without limits, every byte in no
--     span is a space, a bracket, a brace, a comma or a colon, which a
--     token no span covers and a span that stops short of its token's end
--     both fail; no span begins or ends with a space, so none reaches into
--     the indentation or the two spaces before a marker; and a line has no
--     spans exactly when it holds only brackets, braces and a comma after
--     its indentation (point 48), every other line having at least one.
--     With the small limits, `  "0123456789": 1,  … 6 more characters`
--     has key 2–14, number 16–17 then trimmed 20–41 (point 54), and the
--     bytes in none are the indentation at columns 0 and 1, the colon at
--     14, the space at 15, the comma at 17 and the two spaces at 18 and 19;
--     a line such as `  },` has none. The first case checks each byte of
--     each line against the line's spans; the second checks the first and
--     the last byte of each span; the third compares the spans of each line
--     of only brackets, braces and a comma with the empty list, counts the
--     spans of every other line, and checks that the set holds lines of
--     both. A failure names the record, whether the small limits were
--     given, and the line's number and text, with the byte and its column,
--     or the span, or the line's spans.
-- 75. Each span's text is what its kind says, so a caller colouring a
--     span by its kind colours the right thing. On every line of point
--     72's varied set, `varied_records_to_classify`, formatted with the
--     small limits and without limits, the text of a key span or a string
--     span is one whole quoted string: it starts with a quote and ends
--     with the first quote after it that is not part of an escape (point
--     14). A string is a key exactly when it is followed directly by a
--     colon (point 47), so the byte after a key span is a colon and the
--     byte after a string span is not. The text of a number span is a
--     number to the built-in decoder, given one span's text at a time;
--     the formatter itself still decodes nothing (point 20). The text of a
--     literal span is exactly `true`, `false` or `null`, and that of a
--     trimmed span is a marker: `…`, one space, a count, and ` more item`,
--     ` more items`, ` more character` or ` more characters`. With the
--     small limits, `  "{k:v}": "\"q\", and"  … 3 more characters` has
--     key 2–9, string 11–23 then trimmed 25–46, holding `"{k:v}"`,
--     `"\"q\", and"` and `… 3 more characters`, and the bytes after the
--     first two are a colon and a space; a backslash shown here is one
--     byte of the line. The key spans keep the record's keys as written,
--     in its order: without limits, the key spans of four nested records
--     of the set, read line by line, hold exactly their keys, listed by
--     hand, since decoding a record loses the order of its keys: `"a"` to
--     `"f"`, each deeper than the one before, for the record ten levels
--     deep; `"integers"`, `"decimals"`, `"exponents"` then `"minus zero"`,
--     not in sorted order; `"é ü ñ"`, `"emoji"` then `"escaped"`; and
--     `"a"`, `"b"`, `"c"` then `"d"` for `unevenly_spaced_record`. The
--     first case checks each key and string span's first byte, and its end
--     against the string's closing quote; the second checks the byte after
--     each key and string span; the third decodes each number span's text;
--     the fourth and fifth compare each literal and trimmed span's text
--     with the three words and the marker's shape. Each of the five also
--     checks that the set holds what it checks, every literal word and
--     every form of marker among them. The sixth compares, for each of the
--     four records, the texts of its key spans in order with its keys. A
--     failure names the record, whether the small limits were given, and
--     the line's number and text, with the span and its first byte, its
--     end column, its text or the byte after it, or the record and the
--     texts of its key spans.
--
-- The formatter is given JSON text and its lines are checked as text; no
-- config is loaded. Only points 18, 30, 38, 39 and 40 decode a record,
-- with `vim.json.decode`: point 18 to catch what no expected lines thought
-- of, point 30 to count a cut array's items, point 38 to check that its own
-- records are JSON and that a trimmed record's lines are not, point 39 to
-- check that its own records are JSON, point 40 to check that a record
-- longer than the default limits comes out whole; decoding cannot see key
-- order or how a number is written, which point 15 checks on the text, nor
-- how a string is written, which point 16 checks. Point 75 decodes no
-- record, only the text of each number span, one at a time, to check that
-- it is a number. For text that is not valid JSON the lines are not
-- compared with any expected lines: only the
-- checks of points 17 and 42 are made, and point 69 classifies the lines
-- without comparing their spans with any expected spans. With limits, the
-- lines are compared with expected lines or with the lines the same text
-- gives without limits, or with the lines of the same record hiding fewer
-- items (point 31), or searched for `…` outside strings (points 38 and
-- 73), or classified (points 56, 60, 67, 69, 71, 72, 73, 74 and 75). The count of
-- trimmed places is checked against an expected number and against the
-- markers in the lines (points 25, 32, 36, 37, 38, 39, 40 and 41), against
-- the same call on the main thread (point 43), against the trimmed spans of
-- the lines (points 56 and 73) and against an expected number on both sides
-- of classifying the lines (point 67); besides, one case checks that hidden
-- items add nothing to it. The cases of points 44 to 75 give the formatter
-- one line instead, and compare the spans it returns, or the text they
-- hold and leave out, with what is expected, or check that classifying a
-- blank line does not raise (point 50), or check that no span starts in a
-- line's indentation (point 51), or check each span's length in bytes against
-- its token's and its end against the line's byte length (point 65), or look on
-- a line for a span of each kind the formatter lists (point 66), or compare
-- a line's spans with the same line's spans classified again, in another
-- order or by a freshly loaded copy of the formatter, or measure the heap
-- after classifying 100,000 lines (point 67), or measure the heap's growth
-- while classifying a line holding a string of a megabyte (point 68) or a
-- word of a megabyte (point 70), or
-- check that every span of a line of unexpected shape is well formed,
-- classifying it inside `pcall` under an instruction limit (point 69), or
-- compare the spans a copy of the formatter loaded by path, where the
-- editor's global is absent or `require` can load no module, gives a
-- record's lines with expected spans and with the spans the spec's own
-- copy gives them, and check that they are plain data (point 71), or
-- find a varied set's lines of the shapes it must hold, check that every
-- span of every line of the set is well formed, or count each line's
-- spans of each kind and check the order of their kinds (point 72), or
-- check each `…` outside and inside strings on every line of the varied
-- set against the line's trimmed spans, count each record's trimmed spans
-- against its trimmed places, or list the trimmed spans, none, of every
-- line of the set formatted without limits (point 73), or check that every
-- byte of every line of the varied set that is in no span is a space or
-- punctuation, that no span begins or ends with a space, and which lines
-- of the set have no spans (point 74), or compare the text of each span
-- of every line of the varied set with what its kind says, check the byte
-- after each key and string span, and compare the texts of the key spans
-- of four records of the set with their keys as written (point 75);
-- wherever a case reads spans through the spec's helpers, each span's kind
-- is first checked against that list. They decode no record and pass no
-- limits, but for one case of point 56, one of point 60, three of point 67,
-- one of point 69, two of point 71, three of point 72, three of point 73,
-- three of point 74 and five of point 75, which each format a record, or a
-- text that is not valid JSON, with the small limits and classify its
-- lines, the
-- first counting their trimmed spans, the second listing the line each
-- trimmed span is on, the three of
-- point 67 comparing the lines' spans across calls, orders and freshly loaded
-- copies, or the record's lines and trimmed places across two format
-- calls, the one of point 69, which formats each text without limits too,
-- checking that every span of every line is well formed, the two of point
-- 71 comparing the spans a copy loaded by path gives the record's lines
-- with expected spans and with the spec's own copy's, the three of
-- point 72, which format each record of the varied set, the first only
-- looking among its lines for the shapes the set must hold, without
-- classifying them, the other two without limits too, checking that every
-- span of every line is well formed, and how many spans of each kind each
-- line has and in which order, the three of point 73, which format
-- each record of the varied set, the first two without limits too,
-- checking each `…` outside and inside strings against the line's trimmed
-- spans, the third counting each record's trimmed spans against its
-- trimmed places, the three of point 74, which format each record of
-- the varied set without limits too, checking every byte in no span, the
-- first and the last byte of each span, and which lines have no spans,
-- and the five of point 75, which format each record of the varied set
-- without limits too, checking the text of each span against its kind and
-- the byte after each key and string span; the fourth case of point 73
-- formats each record of the varied set without limits only, and lists
-- each line's trimmed spans, and the sixth case of point 75 formats four
-- records of the set without limits only and collects the texts of their
-- key spans.
-- One case of point 65 puts lines in a scratch buffer, the only case that
-- does, and reads each span's text back through the editor. One case of
-- point 66 compares the formatter's list of kinds with the five kinds, and one
-- compares it, after classifying lines, with its copy as the spec loaded it.
--
-- Run with: nvim --headless -u NONE -l tests/jsonl_json_formatter_spec.lua

---@type SpecHelper
local _H = dofile((debug.getinfo(1, "S").source:gsub("^@", "")):match("^(.*)[/\\]") .. "/spec_helper.lua")
local test, assert_eq, assert_deep_eq, assert_nil, assert_match = _H.test, _H.assert_eq, _H.assert_deep_eq, _H.assert_nil, _H.assert_match

package.path = vim.fn.stdpath("config") .. "/lua/?.lua;" .. package.path
local json_formatter = require("andrew.jsonl.json_formatter")

--- The default limits as the module holds them when the spec loads it,
--- before any case has formatted with them (point 41).
local default_limits_as_loaded = vim.deepcopy(json_formatter.DEFAULT_LIMITS)

--- The kinds as the module lists them when the spec loads it, before any
--- case has classified a line (point 66).
local token_kinds_as_loaded = vim.deepcopy(json_formatter.TOKEN_KINDS)

--- Asserts that `text` formats to exactly the lines `expected`; a failure
--- names the text it was given.
---@param text string the JSON text of one record
---@param expected string[] the lines the formatter must return
local function assert_formats(text, expected)
  assert_deep_eq(json_formatter.format(text), expected, vim.inspect(text) .. ":")
end

--- Asserts that `lines` is a list holding only strings, as buffer lines and
--- a worker thread's result must be; a failure starts with `label`.
---@param lines any what the formatter returned
---@param label string names that result in a failure, e.g. "the result"
local function assert_list_of_strings(lines, label)
  assert_eq(vim.islist(lines), true, label .. " is a list: " .. vim.inspect(lines))
  ---@cast lines unknown[]
  for position, line in ipairs(lines) do
    assert_eq(type(line), "string", ("%s, line %d:"):format(label, position))
  end
end

test("a flat object is formatted one member per line", function()
  assert_formats('{"a":1,"b":"x","c":true}', {
    "{",
    '  "a": 1,',
    '  "b": "x",',
    '  "c": true',
    "}",
  })
end)

test("an object with one member has no comma on its member line", function()
  assert_formats('{"a":1}', { "{", '  "a": 1', "}" })
end)

test("the lines come back as a list of strings, in order", function()
  local lines = json_formatter.format('{"a":1,"b":"x","c":true}')
  assert_list_of_strings(lines, "the result")
  assert_eq(#lines, 5, "line count:")
  assert_eq(lines[1], "{", "first line:")
  assert_eq(lines[#lines], "}", "last line:")
end)

test("nested objects and arrays are indented two spaces per level", function()
  assert_formats('{"a":{"b":[1,{"c":null}]},"d":[]}', {
    "{",
    '  "a": {',
    '    "b": [',
    "      1,",
    "      {",
    '        "c": null',
    "      }",
    "    ]",
    "  },",
    '  "d": []',
    "}",
  })
end)

test("an object that is a member's value opens on the member's line and closes at its indentation", function()
  assert_formats('{"a":{"b":1},"c":2}', {
    "{",
    '  "a": {',
    '    "b": 1',
    "  },",
    '  "c": 2',
    "}",
  })
end)

test("an array that is a member's value puts each item on its own line, one level deeper", function()
  assert_formats('{"a":[1,2],"b":3}', {
    "{",
    '  "a": [',
    "    1,",
    "    2",
    "  ],",
    '  "b": 3',
    "}",
  })
end)

test("objects that are items of an array each open and close on lines of their own", function()
  assert_formats('{"a":[{"b":1},{"c":2}]}', {
    "{",
    '  "a": [',
    "    {",
    '      "b": 1',
    "    },",
    "    {",
    '      "c": 2',
    "    }",
    "  ]",
    "}",
  })
end)

test("a closing brace or bracket followed by a sibling ends in a comma and the last one does not", function()
  assert_formats('{"a":{"b":1},"c":[2],"d":{"e":[3]}}', {
    "{",
    '  "a": {',
    '    "b": 1',
    "  },",
    '  "c": [',
    "    2",
    "  ],",
    '  "d": {',
    '    "e": [',
    "      3",
    "    ]",
    "  }",
    "}",
  })
end)

test("an empty object or array is the whole record on one line", function()
  assert_formats("{}", { "{}" })
  assert_formats("[]", { "[]" })
end)

test("whitespace between the brackets of an empty object or array is not kept", function()
  assert_formats("{ }", { "{}" })
  assert_formats("[  ]", { "[]" })
end)

test("an empty object or array that is a member's value stays on the member's line", function()
  assert_formats('{"a":{},"b":[]}', {
    "{",
    '  "a": {},',
    '  "b": []',
    "}",
  })
end)

test("an empty array or object that is an item of an array stays on the item's line", function()
  assert_formats("[[],{}]", {
    "[",
    "  [],",
    "  {}",
    "]",
  })
end)

test("the lines after an empty object or array keep their indentation", function()
  assert_formats('{"a":{"b":{},"c":[],"d":1},"e":2}', {
    "{",
    '  "a": {',
    '    "b": {},',
    '    "c": [],',
    '    "d": 1',
    "  },",
    '  "e": 2',
    "}",
  })
end)

test("an array that is the whole record puts each item on its own line", function()
  assert_formats('[1,"two",false]', {
    "[",
    "  1,",
    '  "two",',
    "  false",
    "]",
  })
end)

test("a number that is the whole record is one line holding the number", function()
  assert_formats("42", { "42" })
end)

test("a string that is the whole record is one line holding the string", function()
  assert_formats('"just text"', { '"just text"' })
end)

test("true, false and null that are the whole record are each one line holding the word", function()
  assert_formats("true", { "true" })
  assert_formats("false", { "false" })
  assert_formats("null", { "null" })
end)

test("spaces before or after a string, number, true, false or null that is the whole record are not kept", function()
  assert_formats("  42", { "42" })
  assert_formats('"just text"  ', { '"just text"' })
  assert_formats(" true ", { "true" })
  assert_formats("null  ", { "null" })
end)

--- The tokens of one record holding a number, a string, a nested array and
--- object, and an empty object, in order.
---@type string[]
local record_tokens = { "{", '"a"', ":", "1", ",", '"b"', ":", "[", "2", ",", "{", '"c"', ":", '"x"', "}", "]", ",", '"d"', ":", "{", "}", "}" }
local compact_record = table.concat(record_tokens)
---@type string[]
local compact_record_lines = {
  "{",
  '  "a": 1,',
  '  "b": [',
  "    2,",
  "    {",
  '      "c": "x"',
  "    }",
  "  ],",
  '  "d": {}',
  "}",
}
--- The record with each kind of whitespace (space, tab, line feed,
--- carriage-return line feed, a mixed run) between every two of its tokens.
---@type string[]
local records_with_whitespace_between_tokens = {}
for _, separator in ipairs({ " ", "\t", "\n", "\r\n", " \t\r\n " }) do
  records_with_whitespace_between_tokens[#records_with_whitespace_between_tokens + 1] =
    table.concat(record_tokens, separator)
end
--- The same record with whitespace of every kind, unevenly placed.
local unevenly_spaced_record = '{ \t"a" :\t1,\r\n  "b":\n[ 2 ,\t{"c" : "x"}\r\n] ,"d" :  {\n}  }'
--- A record whose strings start, end or are filled with spaces.
local spaces_in_strings_record =
  '{ "a" : "  leading" , "b" : "trailing  " , "c" : "repeated   spaces" , " d " : " " }'
--- An object record with whitespace of every kind before and after it.
local record_inside_whitespace = ' \t\r\n{"a":1}\r\n\t '

test("spaces, tabs, line feeds and carriage-return line feeds between the tokens of a record do not change its lines", function()
  assert_formats(compact_record, compact_record_lines)
  for _, text in ipairs(records_with_whitespace_between_tokens) do
    assert_formats(text, compact_record_lines)
  end
  assert_formats(unevenly_spaced_record, compact_record_lines)
end)

test("whitespace before or after an object or array that is the whole record adds no lines or characters", function()
  assert_formats(record_inside_whitespace, { "{", '  "a": 1', "}" })
  assert_formats("\n[1,2]\t", { "[", "  1,", "  2", "]" })
  assert_formats("\r\n[1,2]\r\n", { "[", "  1,", "  2", "]" })
  assert_formats("\t{}\r\n", { "{}" })
end)

test("the formatter's own lines joined with line breaks format to the same lines again", function()
  assert_formats(table.concat(compact_record_lines, "\n"), compact_record_lines)
end)

test("spaces inside a string are kept exactly: leading, trailing and repeated", function()
  assert_formats(spaces_in_strings_record, {
    "{",
    '  "a": "  leading",',
    '  "b": "trailing  ",',
    '  "c": "repeated   spaces",',
    '  " d ": " "',
    "}",
  })
end)

test("no line ends in whitespace", function()
  ---@type string[]
  local texts = vim.list_extend({
    unevenly_spaced_record,
    spaces_in_strings_record,
    record_inside_whitespace,
    table.concat(compact_record_lines, "\r\n"),
  }, records_with_whitespace_between_tokens)
  for _, text in ipairs(texts) do
    for position, line in ipairs(json_formatter.format(text)) do
      assert_nil(line:match("%s$"), ("%s line %d:"):format(vim.inspect(text), position))
    end
  end
end)

--- Records holding only whitespace: a space, a tab, a line feed, a carriage
--- return and a carriage-return line feed alone, repeated, and a mixed run.
---@type string[]
local whitespace_only_records = { " ", "   ", "\t", "\t\t", "\n", "\n\n", "\r", "\r\n", " \t\r\n " }
--- Every blank record: empty text and the records holding only whitespace.
---@type string[]
local blank_records = vim.list_extend({ "" }, whitespace_only_records)

test("empty text formats to an empty list of lines", function()
  assert_formats("", {})
end)

test("text made only of spaces, tabs, line feeds or carriage returns formats to an empty list of lines", function()
  for _, text in ipairs(whitespace_only_records) do
    assert_formats(text, {})
  end
end)

test("a blank record gives an empty list, not a list holding one empty line", function()
  for _, text in ipairs(blank_records) do
    local lines = json_formatter.format(text)
    assert_eq(vim.islist(lines), true, vim.inspect(text) .. " gives a list:")
    assert_eq(#lines, 0, vim.inspect(text) .. " line count:")
  end
end)

test("formatting a blank record does not raise", function()
  for _, text in ipairs(blank_records) do
    local ok, err = pcall(json_formatter.format, text)
    assert_eq(ok, true, vim.inspect(text) .. " raised: " .. tostring(err))
  end
end)

test("a string value holding braces, brackets, a comma and a colon stays one string", function()
  assert_formats('{"s":"a{b}[c],d:e"}', { "{", '  "s": "a{b}[c],d:e"', "}" })
end)

test("a string value holding a quote, a colon and a space is not split and invents no key", function()
  assert_formats('{"a":"name\\": \\"value","b":1}', {
    "{",
    '  "a": "name\\": \\"value",',
    '  "b": 1',
    "}",
  })
  -- Without the space the formatter's own ": " would show if it took the
  -- colon for the end of a key.
  assert_formats('{"a":"name\\":\\"value","b":1}', {
    "{",
    '  "a": "name\\":\\"value",',
    '  "b": 1',
    "}",
  })
end)

test("a key holding a brace, a comma or a colon is kept whole and followed by a colon and a space", function()
  assert_formats('{"{a}":1,"b,c":2,"d:e":3}', {
    "{",
    '  "{a}": 1,',
    '  "b,c": 2,',
    '  "d:e": 3',
    "}",
  })
end)

test("a string item of an array holding ],[ stays one item on one line", function()
  assert_formats('{"a":["x],[y","z"],"b":1}', {
    "{",
    '  "a": [',
    '    "x],[y",',
    '    "z"',
    "  ],",
    '  "b": 1',
    "}",
  })
end)

--- Asserts that the string `value`, as a member's value in an object nested
--- in the record, stays on its member's line and leaves the lines after it
--- as deep as after plain text; a failure names the text it was given.
---@param value string a string as written in JSON text
local function assert_lines_after_string_keep_depth(value)
  assert_formats('{"a":{"b":' .. value .. ',"c":[1]},"d":2}', {
    "{",
    '  "a": {',
    '    "b": ' .. value .. ",",
    '    "c": [',
    "      1",
    "    ]",
    "  },",
    '  "d": 2',
    "}",
  })
end

test("the lines after a string holding structural characters are indented as after plain text", function()
  for _, value in ipairs({ '"plain text"', '"x}],[{y: z"', '"{"', '"]"', '","', '":"' }) do
    assert_lines_after_string_keep_depth(value)
  end
end)

test("a string value holding escaped quotes and a comma stays one string and the next member is on the following line", function()
  assert_formats('{"a":"say \\"hi\\", ok","b":1}', { "{", '  "a": "say \\"hi\\", ok",', '  "b": 1', "}" })
  -- With the comma between the two escaped quotes, a formatter that took an
  -- escaped quote for the end of the string would break the line there.
  assert_formats('{"a":"say \\"hi, ok\\"","b":1}', { "{", '  "a": "say \\"hi, ok\\"",', '  "b": 1', "}" })
end)

test("a string value ending in an escaped backslash ends at its own closing quote", function()
  assert_formats('{"a":"path\\\\","b":1}', { "{", '  "a": "path\\\\",', '  "b": 1', "}" })
end)

test("a string value holding an escaped backslash and then an escaped quote is one string", function()
  assert_formats('{"a":"\\\\\\"","b":1}', { "{", '  "a": "\\\\\\"",', '  "b": 1', "}" })
end)

test("a string value holding only an escaped backslash is one string", function()
  assert_formats('{"a":"\\\\","b":1}', { "{", '  "a": "\\\\",', '  "b": 1', "}" })
end)

test("the lines after a string holding an escaped quote and then a comma or closing brace are indented as after plain text", function()
  for _, value in ipairs({ '"\\","', '"\\"}"' }) do
    assert_lines_after_string_keep_depth(value)
  end
end)

--- Strings holding escaped quotes and backslashes, as written in JSON text.
---@type string[]
local strings_with_escapes =
  { '"say \\"hi\\", ok"', '"say \\"hi, ok\\""', '"path\\\\"', '"\\\\\\""', '"\\\\"', '"\\","', '"\\"}"' }

--- Asserts that the string `key`, as the first key of an object record, is
--- kept whole and followed by a colon and a space, with the next member on
--- the following line; a failure names the text it was given.
---@param key string a string as written in JSON text
local function assert_key_kept_as_written(key)
  assert_formats("{" .. key .. ':1,"b":2}', { "{", "  " .. key .. ": 1,", '  "b": 2', "}" })
end

test("a key holding escaped quotes or backslashes is kept whole and the next member is on the following line", function()
  for _, key in ipairs(strings_with_escapes) do
    assert_key_kept_as_written(key)
  end
end)

test("members keep the order the record has them, at every level of nesting", function()
  assert_formats('{"zeta":{"zeta":1,"alpha":2,"mid":3},"alpha":[{"zeta":1,"alpha":2,"mid":3}],"mid":3}', {
    "{",
    '  "zeta": {',
    '    "zeta": 1,',
    '    "alpha": 2,',
    '    "mid": 3',
    "  },",
    '  "alpha": [',
    "    {",
    '      "zeta": 1,',
    '      "alpha": 2,',
    '      "mid": 3',
    "    }",
    "  ],",
    '  "mid": 3',
    "}",
  })
  -- A decoder's key order changes from one Neovim process to the next;
  -- decoding and encoding again almost never gave back both this record and
  -- the one above in the same process (11 of 8,300 spec runs measured). The
  -- check that does not depend on chance is point 20's count of calls to the
  -- decoder and encoder.
  assert_formats('{"mid":{"mid":1,"zeta":2,"alpha":3},"zeta":[{"mid":1,"zeta":2,"alpha":3}],"alpha":3}', {
    "{",
    '  "mid": {',
    '    "mid": 1,',
    '    "zeta": 2,',
    '    "alpha": 3',
    "  },",
    '  "zeta": [',
    "    {",
    '      "mid": 1,',
    '      "zeta": 2,',
    '      "alpha": 3',
    "    }",
    "  ],",
    '  "alpha": 3',
    "}",
  })
end)

--- Asserts that `value`, as a member's value and as an item of an array,
--- comes out exactly as it is written; a failure names the text it was given.
---@param value string a value as written in JSON text
local function assert_value_kept_as_written(value)
  assert_formats('{"a":' .. value .. ',"b":[' .. value .. ",1]}", {
    "{",
    '  "a": ' .. value .. ",",
    '  "b": [',
    "    " .. value .. ",",
    "    1",
    "  ]",
    "}",
  })
end

--- Asserts that the number `value`, as the whole record, as a member's value
--- and as an item of an array, comes out exactly as it is written; a failure
--- names the text it was given.
---@param value string a number as written in JSON text
local function assert_number_kept_as_written(value)
  assert_formats(value, { value })
  assert_value_kept_as_written(value)
end

test("a number with an exponent is kept as written: 1.2e-3 and 1E+2", function()
  for _, value in ipairs({ "1.2e-3", "1E+2" }) do
    assert_number_kept_as_written(value)
  end
end)

test("a number keeps its trailing zeros: 18.40 and 1.0", function()
  for _, value in ipairs({ "18.40", "1.0" }) do
    assert_number_kept_as_written(value)
  end
end)

test("an integer of twenty digits keeps every digit", function()
  assert_number_kept_as_written("12345678901234567890")
end)

test("-0.5, -0 and 0 are kept as written", function()
  -- 0 is the only record in this spec that is one character long and not
  -- blank.
  for _, value in ipairs({ "-0.5", "-0", "0" }) do
    assert_number_kept_as_written(value)
  end
end)

test("true, false and null stay lowercase words as a member's value and as an item of an array", function()
  for _, value in ipairs({ "true", "false", "null" }) do
    assert_value_kept_as_written(value)
  end
end)

test("a string that looks like a number, true, false or null keeps its quotes", function()
  for _, value in ipairs({ '"1"', '"1.0"', '"true"', '"false"', '"null"' }) do
    assert_value_kept_as_written(value)
  end
end)

--- Asserts that `value` is `bytes` long as written in this file. The length
--- is counted by hand, so a Lua escape or an editor that changed the text is
--- caught before the formatter is asked anything.
---@param value string a string as written in JSON text
---@param bytes integer the length of `value` in bytes, counted by hand
local function assert_bytes_as_written(value, bytes)
  assert_eq(#value, bytes, vim.inspect(value) .. ", bytes as written:")
end

--- Asserts that the string `value` is `byte_length` bytes long as written in
--- the record and in the lines, and that it comes out with exactly its bytes
--- as the whole record, as a member's value, as an item of an array and as a
--- key; a failure names the text it was given.
---@param value string a string as written in JSON text
---@param byte_length integer the bytes of `value`, counted by hand
local function assert_string_kept_byte_for_byte(value, byte_length)
  assert_bytes_as_written(value, byte_length)
  local record_line = json_formatter.format(value)[1] or ""
  assert_eq(#record_line, byte_length, vim.inspect(value) .. " bytes in the line of the whole record:")
  local member_line = json_formatter.format('{"a":' .. value .. "}")[2] or ""
  assert_eq(#member_line - #'  "a": ', byte_length, vim.inspect(value) .. " bytes in the member's line:")
  assert_formats(value, { value })
  assert_value_kept_as_written(value)
  assert_key_kept_as_written(value)
end

test("a string holding the escapes \\n, \\t and \\u00e9 keeps them as written, on one line", function()
  assert_string_kept_byte_for_byte('"line1\\nline2\\t\\u00e9"', 22)
end)

test("a string of multi-byte characters written directly keeps their bytes: accented letters, a check mark, CJK characters and a four-byte emoji", function()
  -- é, ü and ñ are two bytes each, the check mark and each CJK character
  -- three, the emoji four.
  assert_string_kept_byte_for_byte('"é ü ñ ✓ 漢字 😀"', 26)
end)

test('the empty string stays ""', function()
  assert_string_kept_byte_for_byte('""', 2)
end)

test("a string holding the escapes \\/, \\b, \\f and \\r keeps each as written", function()
  assert_string_kept_byte_for_byte('"\\/\\b\\f\\r"', 10)
end)

test("a \\u escape for a surrogate pair is kept as its two escapes", function()
  assert_string_kept_byte_for_byte('"\\ud83d\\ude00"', 14)
end)

--- Instructions the formatter may run formatting one short text, or
--- classifying one line, before it counts as looping; every text and line in
--- this spec needs a few hundred at most.
local INSTRUCTIONS_BEFORE_LOOPING = 1000000

--- Calls `action` with the arguments given, inside `pcall`, under a count
--- hook that raises once `INSTRUCTIONS_BEFORE_LOOPING` instructions have run,
--- and returns what `pcall` returns (points 17 and 69). A count hook is not
--- called inside compiled code, so the JIT is off while the hook turns a loop
--- into an error, and the code earlier cases compiled is flushed: turning the
--- JIT off does not stop that code from running.
---@param action function the formatter's `format` or `spans`
---@param ... any the arguments, passed as given: one left out stays left out
---@return boolean has_returned
---@return any first_result what `action` returned first, or what it raised
---@return any second_result what `action` returned second
local function pcall_before_looping(action, ...)
  jit.off()
  jit.flush()
  debug.sethook(function()
    error(("still running after %d instructions"):format(INSTRUCTIONS_BEFORE_LOOPING))
  end, "", INSTRUCTIONS_BEFORE_LOOPING)
  local has_returned, first_result, second_result = pcall(action, ...)
  debug.sethook()
  jit.on()
  return has_returned, first_result, second_result
end

--- Asserts that formatting `text` with `limits` returns, without raising and
--- without looping, a list of strings none of which holds a line feed or a
--- carriage return, and a count of trimmed places that is a number, and
--- returns those strings, the lines, for point 69 to classify. A failure
--- names the text and whether the small limits were given.
---@param text string text that is not valid JSON
---@param limits JsonTrimLimits? `SMALL_LIMITS`, or nil to give the text alone
---@return string[] lines the lines the formatter returned
local function assert_formats_to_lines_without_line_breaks(text, limits)
  local label = vim.inspect(text) .. (limits and " with small limits" or "")
  -- Without limits the formatter is given the text alone, as point 17 has
  -- it: passing nil is a call of its own (point 40).
  ---@type boolean, any, any
  local ok, lines, trimmed_places
  if limits then
    ok, lines, trimmed_places = pcall_before_looping(json_formatter.format, text, limits)
  else
    ok, lines, trimmed_places = pcall_before_looping(json_formatter.format, text)
  end
  assert_eq(ok, true, label .. " raised: " .. tostring(lines))
  assert_list_of_strings(lines, "the result for " .. label)
  for position, line in ipairs(lines) do
    assert_nil(line:find("[\r\n]"), ("%s line %d holds a line break:"):format(label, position))
  end
  assert_eq(type(trimmed_places), "number", label .. ", the type of the trimmed places:")
  return lines
end

--- Text that is not valid JSON: closers with nothing open, a record cut off
--- after a colon or inside a string, plain words, a lone backslash at the end
--- of a string, a comma or a colon alone.
---@type string[]
local texts_that_are_not_json = {
  "}}}",
  '{"a":',
  '{"a":"never closes',
  "only plain words and not JSON",
  '{"a":"ends in a lone backslash \\',
  ",",
  ":",
}

test("text that is not valid JSON returns a list of lines without raising or looping", function()
  for _, text in ipairs(texts_that_are_not_json) do
    assert_formats_to_lines_without_line_breaks(text)
  end
end)

--- Texts with a raw line feed, carriage return or both inside a string.
---@type string[]
local texts_with_a_raw_line_break_inside_a_string = {
  '{"a":"one\ntwo"}',
  '{"a":"one\ntwo\nthree"}',
  '{"a":"one\r\ntwo"}',
  '{"a":"one\rtwo"}',
  '"one\ntwo"',
  '{"o\nne":1}',
  '{"a":"never\ncloses',
}

test("a raw line break inside a string gives lines none of which holds a line break", function()
  for _, text in ipairs(texts_with_a_raw_line_break_inside_a_string) do
    assert_formats_to_lines_without_line_breaks(text)
  end
end)

--- Texts with a raw line break between words that are not JSON.
---@type string[]
local texts_with_a_raw_line_break_between_words = { "plain\nwords", "plain\r\nwords", '{"a":tr\nue}' }

test("a raw line break between words that are not JSON gives no line holding a line break", function()
  for _, text in ipairs(texts_with_a_raw_line_break_between_words) do
    assert_formats_to_lines_without_line_breaks(text)
  end
end)

--- Texts closing braces and brackets with nothing open.
---@type string[]
local texts_closing_what_is_not_open = { "]]]", "}]", '}]{"a":[1]}' }

test("closing braces and brackets with nothing open do not raise", function()
  for _, text in ipairs(texts_closing_what_is_not_open) do
    assert_formats_to_lines_without_line_breaks(text)
  end
end)

--- The 300 items of a long array, in turn a number, a string holding a comma
--- and brackets, and an object.
---@type string[]
local long_array_items = {}
for item = 1, 300 do
  long_array_items[item] = ({ tostring(item), '"item ' .. item .. ', [x]"', '{"n":' .. item .. "}" })[item % 3 + 1]
end

--- Valid records of every shape the formatter must lay out, as written in
--- JSON text.
---@type string[]
local varied_records = {
  -- Ten levels of nesting.
  '{"a":[{"b":{"c":[[{"d":{"e":[1,{"f":"ten levels deep"}]}}]]}}]}',
  "[" .. table.concat(long_array_items, ",") .. "]",
  -- Empty objects and arrays as members' values and as items of arrays.
  '{"a":{},"b":[],"c":[{},[],{"d":{}},[[]]],"e":{"f":{"g":[]}}}',
  '{"s":"a{b}[c],d:e","t":["x],[y","}{",":"],"{k:v}":"\\"q\\", and \\\\"}',
  "[" .. table.concat(strings_with_escapes, ",") .. "]",
  '{"é ü ñ":"✓ 漢字 😀","emoji":["😀","\\ud83d\\ude00"],"escaped":"\\u00e9\\n\\t\\/\\b\\f\\r"}',
  '{"integers":[0,42,-7,12345678901234567890],"decimals":[18.40,-0.5,3.14],"exponents":[1.2e-3,1E+2,-6.02E23],"minus zero":-0}',
  '{"yes":true,"no":false,"nothing":null,"words":[true,false,null]}',
  '[1,"two",false,null,[],{}]',
  '"a bare string, {with} [structure]: \\"quoted\\""',
  -- A string that is the whole record and looks like a number.
  '"1.0"',
  "-1.5e10",
  compact_record,
  unevenly_spaced_record,
}

--- Asserts that the built-in decoder accepts `text`, one of this spec's
--- records, and returns the value it decodes to. Checked before what is
--- asserted of the formatter, so a record this spec wrote wrongly is not
--- taken for one the formatter broke.
---@param text string the JSON text of one record
---@return any value
local function assert_record_decodes(text)
  local record_decodes, record_value = pcall(vim.json.decode, text)
  assert_eq(record_decodes, true, vim.inspect(text) .. " is not JSON the decoder accepts: " .. tostring(record_value))
  return record_value
end

--- Asserts that `text`, one of this spec's records, formatted without
--- limits gives lines that, joined with line feeds, the built-in decoder
--- accepts and decodes to the same value as the record; a failure names
--- the record `record_name`.
---@param text string the JSON text of one record
---@param record_name string names the record in a failure
local function assert_lines_decode_to_the_record(text, record_name)
  local record_value = assert_record_decodes(text)
  -- No limits: it is the untrimmed lines that must decode.
  local lines = json_formatter.format(text)
  local lines_decode, lines_value = pcall(vim.json.decode, table.concat(lines, "\n"))
  assert_eq(lines_decode, true, record_name .. " formats to lines that do not decode: " .. tostring(lines_value))
  assert_deep_eq(lines_value, record_value, record_name .. " formats to lines that decode to another value:")
end

test("the lines of every record in a varied set, joined with line feeds, decode to the same value as the record", function()
  for _, text in ipairs(varied_records) do
    assert_lines_decode_to_the_record(text, vim.inspect(text))
  end
end)

--- The formatter's own file, as the record preview's worker thread loads it.
local json_formatter_path = vim.fn.stdpath("config") .. "/lua/andrew/jsonl/json_formatter.lua"
--- How long a case waits for a worker thread's result before it fails.
local WORKER_RESULT_LIMIT_MS = 5000

--- Runs in a worker thread (`vim.uv.new_work`), in a Lua state of its own
--- that sees none of this file's locals, so all it needs comes as arguments.
--- Loads the formatter by path, with nothing `require` could load, and
--- formats `text`: with the text alone, or, when `with_default_limits` is
--- true, with the default limits read from the formatter loaded there.
--- Returns true, the lines packed with `vim.mpack` (a worker thread hands
--- back strings, numbers and booleans, not tables) and the trimmed places,
--- or false and the error. A loop becomes an error as in point 17: a worker
--- thread that never ends would keep the process from exiting.
---@param module_path string
---@param text string
---@param instruction_limit integer
---@param with_default_limits boolean?
---@return boolean is_formatted
---@return string packed_lines_or_error
---@return integer? trimmed_places
local function format_in_worker_thread(module_path, text, instruction_limit, with_default_limits)
  -- The worker thread's runtime path loader would find this config's modules.
  package.loaders = {}
  jit.off()
  jit.flush()
  debug.sethook(function()
    error(("still running after %d instructions"):format(instruction_limit))
  end, "", instruction_limit)
  local is_formatted, packed_lines_or_error, trimmed_places = pcall(function()
    ---@module "andrew.jsonl.json_formatter"
    local formatter = dofile(module_path)
    if not with_default_limits then
      return vim.mpack.encode((formatter.format(text)))
    end
    local lines, places = formatter.format(text, formatter.DEFAULT_LIMITS)
    return vim.mpack.encode(lines), places
  end)
  debug.sethook()
  return is_formatted, tostring(packed_lines_or_error), trimmed_places
end

--- Formats `text` in a worker thread with `format_in_worker_thread` and
--- waits for its result, at most `WORKER_RESULT_LIMIT_MS`. Asserts that the
--- result came in time and that the worker thread did not fail, and returns
--- the lines unpacked, checked to be a list of strings, and the trimmed
--- places as they came back.
---@param text string
---@param with_default_limits boolean? true to format with the default limits, else with the text alone
---@return string[] lines
---@return any trimmed_places
local function result_from_worker_thread(text, with_default_limits)
  ---@type { is_formatted: boolean?, packed_lines_or_error: string?, trimmed_places: any }?
  local worker_result = nil
  vim.uv
    .new_work(
      format_in_worker_thread,
      ---@param is_formatted boolean?
      ---@param packed_lines_or_error string?
      ---@param trimmed_places any
      function(is_formatted, packed_lines_or_error, trimmed_places)
        worker_result = { is_formatted = is_formatted, packed_lines_or_error = packed_lines_or_error, trimmed_places = trimmed_places }
      end
    )
    :queue(json_formatter_path, text, INSTRUCTIONS_BEFORE_LOOPING, with_default_limits)
  local has_answered = vim.wait(WORKER_RESULT_LIMIT_MS, function()
    return worker_result ~= nil
  end, 10)
  assert_eq(has_answered, true, ("no result from the worker thread within %d ms:"):format(WORKER_RESULT_LIMIT_MS))
  ---@cast worker_result -nil
  assert_eq(worker_result.is_formatted, true, "the worker thread failed: " .. tostring(worker_result.packed_lines_or_error))
  local lines = vim.mpack.decode(worker_result.packed_lines_or_error --[[@as string]])
  assert_list_of_strings(lines, "the worker thread's result")
  ---@cast lines string[]
  return lines, worker_result.trimmed_places
end

test("the formatter loaded by path in a worker thread hands back, as a list of strings, the lines it gives a nested record on the main thread", function()
  local lines = result_from_worker_thread(compact_record)
  assert_deep_eq(lines, json_formatter.format(compact_record), "lines from the worker thread:")
end)

--- Every global of this Lua state, `_G` included, in a table of their own,
--- for the formatter's file to be loaded in.
---@return table<string, any>
local function copy_of_globals()
  ---@type table<string, any>
  local environment = {}
  for name, value in pairs(_G --[[@as table<string, any>]]) do
    environment[name] = value
  end
  environment._G = environment
  return environment
end

test("the formatter loaded by path where the editor's global is absent formats a record", function()
  local environment = copy_of_globals()
  environment.vim = nil
  ---@module "andrew.jsonl.json_formatter"
  local formatter = setfenv(assert(loadfile(json_formatter_path)), environment)()
  assert_deep_eq(formatter.format(compact_record), compact_record_lines, "without the editor's global:")
end)

test("the formatter loaded by path where require can load no module formats a record", function()
  local environment = copy_of_globals()
  ---@param module_name string
  environment.require = function(module_name)
    error("the formatter requires " .. module_name)
  end
  ---@module "andrew.jsonl.json_formatter"
  local formatter = setfenv(assert(loadfile(json_formatter_path)), environment)()
  assert_deep_eq(formatter.format(compact_record), compact_record_lines, "without a module loader:")
end)

--- Runs `action` with the built-in JSON decoder and encoder replaced by
--- counting ones, and puts the real ones back before returning, whether or
--- not `action` raised. It asserts nothing itself, since an assert raises and
--- would leave the counting ones in place.
---@param action fun()
---@return boolean has_returned
---@return string error_text `tostring` of what `action` raised ("nil" when it returned)
---@return integer decoder_calls
---@return integer encoder_calls
local function count_json_calls(action)
  local real_decode, real_encode = vim.json.decode, vim.json.encode
  local decoder_calls, encoder_calls = 0, 0
  -- `vim.json.decode` and `vim.json.encode` reject an `opts` that is nil, so
  -- it is passed on only when it is given.
  ---@param str string
  ---@param opts? vim.json.decode.Opts
  ---@return any
  local function counting_decode(str, opts)
    decoder_calls = decoder_calls + 1
    if opts == nil then
      return real_decode(str)
    end
    return real_decode(str, opts)
  end
  ---@param obj any
  ---@param opts? vim.json.encode.Opts
  ---@return string
  local function counting_encode(obj, opts)
    encoder_calls = encoder_calls + 1
    if opts == nil then
      return real_encode(obj)
    end
    return real_encode(obj, opts)
  end
  vim.json.decode, vim.json.encode = counting_decode, counting_encode
  local has_returned, error_value = pcall(action)
  vim.json.decode, vim.json.encode = real_decode, real_encode -- finally: always restore
  return has_returned, tostring(error_value), decoder_calls, encoder_calls
end

--- Loads the formatter by path and formats `text` while calls to the JSON
--- decoder and encoder are counted, and asserts that it returned and made
--- none. It is loaded inside the count, not taken from the `require` at the
--- top of this file, so a decoder the formatter keeps from when it loaded is
--- the counting one too.
---@param text string
---@param label string
local function assert_formats_without_json_calls(text, label)
  local has_returned, error_text, decoder_calls, encoder_calls = count_json_calls(function()
    dofile(json_formatter_path).format(text)
  end)
  assert_eq(has_returned, true, label .. " raised: " .. error_text)
  assert_eq(decoder_calls, 0, label .. ", calls to the decoder:")
  assert_eq(encoder_calls, 0, label .. ", calls to the encoder:")
end

test("the count of calls to the JSON decoder and encoder sees every call and puts the real ones back when what it counts raises", function()
  local real_decode, real_encode = vim.json.decode, vim.json.encode
  local has_returned, _, decoder_calls, encoder_calls = count_json_calls(function()
    vim.json.encode(vim.json.decode("[1]"))
    error("raised on purpose")
  end)
  assert_eq(has_returned, false, "the counted function raised:")
  assert_eq(decoder_calls, 1, "calls to the decoder:")
  assert_eq(encoder_calls, 1, "calls to the encoder:")
  assert_eq(vim.json.decode == real_decode, true, "the real decoder is back:")
  assert_eq(vim.json.encode == real_encode, true, "the real encoder is back:")
end)

test("formatting a small record calls the built-in JSON decoder and encoder zero times", function()
  assert_formats_without_json_calls(compact_record, "the small record")
end)

--- The varied set of point 18, many times over, as the items of one array.
---@type string[]
local large_record_items = {}
for copy = 1, 300 do
  large_record_items[copy] = table.concat(varied_records, ",")
end
local large_record = "[" .. table.concat(large_record_items, ",") .. "]"

test("formatting a record of more than a megabyte calls the built-in JSON decoder and encoder zero times", function()
  assert_eq(#large_record >= 1024 * 1024, true, "the large record is at least a megabyte: " .. #large_record .. " bytes;")
  assert_formats_without_json_calls(large_record, "the large record")
end)

--- The small limits point 21 describes.
---@type JsonTrimLimits
local SMALL_LIMITS = { array_items = 3, string_characters = 10 }

--- Asserts that `text` formats with the small limits to exactly the lines
--- `expected`; a failure names the text it was given, or `record_name` for
--- a record too long to print.
---@param text string the JSON text of one record
---@param expected string[] the lines the formatter must return
---@param record_name? string names the record in a failure instead of its text
local function assert_formats_with_small_limits(text, expected, record_name)
  assert_deep_eq(json_formatter.format(text, SMALL_LIMITS), expected, (record_name or vim.inspect(text)) .. " with small limits:")
end

--- Asserts that `text` formats with the small limits to exactly the lines it
--- gives without limits; a failure names the text it was given.
---@param text string the JSON text of one record
local function assert_small_limits_change_nothing(text)
  assert_formats_with_small_limits(text, (json_formatter.format(text)))
end

--- The positions in `lines` of the lines holding `piece`, found as plain text.
---@param lines string[] lines the formatter returned
---@param piece string the text to look for
---@return integer[] positions
local function positions_of_lines_holding(lines, piece)
  ---@type integer[]
  local positions = {}
  for position, line in ipairs(lines) do
    if line:find(piece, 1, true) then
      positions[#positions + 1] = position
    end
  end
  return positions
end

--- The JSON texts of `records`, in order.
---@param records { text: string }[]
---@return string[] texts
local function texts_of(records)
  ---@type string[]
  local texts = {}
  for _, record in ipairs(records) do
    texts[#texts + 1] = record.text
  end
  return texts
end

--- Asserts that no line `texts` format to with the small limits holds a
--- marker stating that zero items or characters were left out; a failure
--- names the text and the line's position.
---@param texts string[] the JSON texts of one record each
local function assert_no_marker_states_zero_left_out(texts)
  for _, text in ipairs(texts) do
    for position, line in ipairs((json_formatter.format(text, SMALL_LIMITS))) do
      assert_nil(line:find("… 0 ", 1, true), vim.inspect(text) .. " with small limits, line " .. position .. ":")
    end
  end
end

--- Asserts that `text` formatted with `limits` reports `expected` trimmed
--- places, as a plain whole number, and that its lines hold exactly as many
--- markers, each counted by its `…`; a failure names the text and whether
--- the small limits were given. Only for records whose strings hold no `…`.
---@param text string the JSON text of one record
---@param limits JsonTrimLimits? `SMALL_LIMITS`, or nil to show everything
---@param expected integer the trimmed places the record must report
local function assert_reports_trimmed_places(text, limits, expected)
  local label = vim.inspect(text) .. (limits and " with small limits" or " without limits")
  local lines, trimmed_places = json_formatter.format(text, limits)
  assert_eq(type(trimmed_places), "number", label .. ", the type of the trimmed places:")
  assert_eq(trimmed_places, expected, label .. ", trimmed places:")
  local markers = 0
  for _, line in ipairs(lines) do
    local _, markers_on_line = line:gsub("…", "")
    markers = markers + markers_on_line
  end
  assert_eq(markers, trimmed_places, label .. ", markers in the lines against the trimmed places:")
end

test("an array that is the whole record with more items than the limit shows its first items and then a marker line", function()
  assert_formats_with_small_limits("[1,2,3,4,5]", { "[", "  1,", "  2,", "  3,", "  … 2 more items", "]" })
end)

test("an array that is a member's value with more items than the limit is cut the same way and its closing bracket keeps its comma", function()
  assert_formats_with_small_limits('{"h":[1,2,3,4,5],"z":1}', {
    "{",
    '  "h": [',
    "    1,",
    "    2,",
    "    3,",
    "    … 2 more items",
    "  ],",
    '  "z": 1',
    "}",
  })
end)

--- Records holding one cut array at different depths, each with the
--- indentation of that array's items.
---@type { text: string, item_indentation: string }[]
local records_with_a_cut_array = {
  { text = "[1,2,3,4,5]", item_indentation = "  " },
  { text = '{"h":[1,2,3,4,5],"z":1}', item_indentation = "    " },
  { text = '{"a":{"b":[1,2,3,4,5]},"z":[]}', item_indentation = "      " },
}

test("the marker line is indented as the array's items are and holds nothing but the marker", function()
  for _, record in ipairs(records_with_a_cut_array) do
    local lines = json_formatter.format(record.text, SMALL_LIMITS)
    local marker_positions = positions_of_lines_holding(lines, "…")
    local label = vim.inspect(record.text) .. " with small limits"
    assert_eq(#marker_positions, 1, label .. ", lines holding a marker:")
    local marker_position = marker_positions[1]
    assert_eq(lines[marker_position], record.item_indentation .. "… 2 more items", label .. ", the marker line:")
    assert_eq(lines[marker_position - 1], record.item_indentation .. "3,", label .. ", the line before the marker:")
  end
end)

test("the last shown item's line ends in a comma, whether the item is a number, a string, an object or an array", function()
  assert_formats_with_small_limits("[1,2,3,4,5]", { "[", "  1,", "  2,", "  3,", "  … 2 more items", "]" })
  assert_formats_with_small_limits('["a","b","c","d","e"]', { "[", '  "a",', '  "b",', '  "c",', "  … 2 more items", "]" })
  assert_formats_with_small_limits('[1,2,{"c":3},4,5]', {
    "[",
    "  1,",
    "  2,",
    "  {",
    '    "c": 3',
    "  },",
    "  … 2 more items",
    "]",
  })
  assert_formats_with_small_limits("[1,2,[3],4,5]", { "[", "  1,", "  2,", "  [", "    3", "  ],", "  … 2 more items", "]" })
end)

test("the shown items are the array's first ones, in order, each laid out as without limits, an object or array item on its usual lines", function()
  local text = '[{"a":1,"b":[2,3]},[4,5],{"c":6},7,8]'
  assert_formats_with_small_limits(text, {
    "[",
    "  {",
    '    "a": 1,',
    '    "b": [',
    "      2,",
    "      3",
    "    ]",
    "  },",
    "  [",
    "    4,",
    "    5",
    "  ],",
    "  {",
    '    "c": 6',
    "  },",
    "  … 2 more items",
    "]",
  })
  local lines_with_limits = json_formatter.format(text, SMALL_LIMITS)
  local lines_without_limits = json_formatter.format(text)
  assert_deep_eq(
    vim.list_slice(lines_with_limits, 1, 15),
    vim.list_slice(lines_without_limits, 1, 15),
    vim.inspect(text) .. ", the shown items' lines with small limits and without limits:"
  )
end)

--- Records whose every array has fewer items than the small limits allow.
---@type string[]
local records_with_short_arrays = {
  "[]",
  "[1]",
  "[1,2]",
  '{"h":[],"z":1}',
  '{"h":[1],"z":1}',
  '{"h":[1,2],"z":1}',
  '[{"a":[1,2]},[3]]',
  "[[1,2],[1]]",
  "[[],1]",
}

test("an array with fewer items than the limit comes out as it does without limits", function()
  for _, text in ipairs(records_with_short_arrays) do
    assert_small_limits_change_nothing(text)
  end
end)

test("a string that is the whole record with more characters than the limit shows its first characters, closed with a quote, then a marker", function()
  assert_formats_with_small_limits('"0123456789abcdef"', { '"0123456789"  … 6 more characters' })
end)

test("a string that is the last member's value with more characters than the limit is cut the same way on the member's line", function()
  assert_formats_with_small_limits('{"t":"0123456789abcdef"}', { "{", '  "t": "0123456789"  … 6 more characters', "}" })
end)

--- The shown part of the long string `value`, as written in JSON text, with
--- the small limits: its first characters between quotes.
---@param value string a string of single-byte characters as written in JSON text
---@return string
local function shown_part_of(value)
  return '"' .. value:sub(2, 1 + SMALL_LIMITS.string_characters) .. '"'
end

--- Strings of plain single-byte characters with more characters than the
--- small limits allow, as written in JSON text; each cut leaves out 2, 6, 16
--- or 90 characters.
---@type string[]
local long_strings = { '"0123456789ab"', '"0123456789abcdef"', '"abcdefghijklmnopqrstuvwxyz"', '"' .. ("x"):rep(100) .. '"' }

--- The line a long string gives with the small limits as the whole record
--- and as the last member's value, without the member's indentation and key,
--- and the label a failure names it by.
---@param value string a string as written in JSON text
---@return { label: string, line: string }[]
local function lines_of_cut_string(value)
  local member_line = json_formatter.format('{"t":' .. value .. "}", SMALL_LIMITS)[2] or ""
  return {
    {
      label = vim.inspect(value) .. " as the whole record with small limits",
      line = json_formatter.format(value, SMALL_LIMITS)[1] or "",
    },
    {
      label = vim.inspect(value) .. " as the last member's value with small limits",
      line = (member_line:gsub('^  "t": ', "", 1)),
    },
  }
end

--- The shown part, without its quotes, and the count in the marker on
--- `cut.line`, the line of a cut string; asserts that the line is a shown
--- part and a marker.
---@param cut { label: string, line: string }
---@return string shown
---@return string left_out the count as written
local function shown_part_and_left_out(cut)
  ---@type string?, string?
  local shown, left_out = cut.line:match('^"(.*)"  … (%d+) more characters$')
  assert_eq(type(shown), "string", cut.label .. ", a shown part and a marker in " .. vim.inspect(cut.line) .. ":")
  ---@cast shown -nil
  ---@cast left_out -nil
  return shown, left_out
end

test("the shown part of a cut string is its first characters between quotes, though the record's closing quote is not reached", function()
  for _, value in ipairs(long_strings) do
    for _, cut in ipairs(lines_of_cut_string(value)) do
      assert_eq(cut.line:sub(1, 12), shown_part_of(value), cut.label .. ", the shown part:")
    end
  end
end)

test("exactly two spaces separate a cut string's closing quote from its marker", function()
  for _, value in ipairs(long_strings) do
    for _, cut in ipairs(lines_of_cut_string(value)) do
      assert_eq(cut.line:sub(12, 14 + #"…"), '"  …', cut.label .. ", from the closing quote to the marker:")
    end
  end
end)

test("the characters shown plus the count in the marker equal the characters of the string as the record writes it", function()
  for _, value in ipairs(long_strings) do
    for _, cut in ipairs(lines_of_cut_string(value)) do
      local shown, left_out = shown_part_and_left_out(cut)
      assert_eq(#shown + tonumber(left_out), #value - 2, cut.label .. ", characters shown plus characters left out:")
    end
  end
end)

test("a cut string stays on one line, the line its marker is on", function()
  for _, value in ipairs(long_strings) do
    for _, text in ipairs({ value, '{"t":' .. value .. "}", '{"a":{"t":' .. value .. "}}" }) do
      local label = vim.inspect(text) .. " with small limits"
      local lines_with_limits = json_formatter.format(text, SMALL_LIMITS)
      assert_eq(#lines_with_limits, #json_formatter.format(text), label .. ", lines as many as without limits:")
      local shown_part_and_marker = shown_part_of(value) .. "  …"
      local positions = positions_of_lines_holding(lines_with_limits, shown_part_and_marker)
      assert_eq(#positions, 1, label .. ", lines holding the shown part and the marker:")
    end
  end
end)

--- Records whose every string has fewer characters than the small limits
--- allow.
---@type string[]
local records_with_short_strings = {
  '""',
  '"a"',
  '"012345678"',
  '{"t":"012345678"}',
  '{"a":"x","t":"012345678"}',
  '{"t":"","z":1}',
  '["abc","012345678"]',
  '["",""]',
  '{"012345678":1,"b":2}',
  '{"":1}',
}

test("a string with fewer characters than the limit comes out as it does without limits", function()
  for _, text in ipairs(records_with_short_strings) do
    assert_small_limits_change_nothing(text)
  end
end)

test("a string that is a member's value with more characters than the limit keeps its comma before the marker when another member follows", function()
  assert_formats_with_small_limits('{"t":"0123456789abcdef","z":1}', { "{", '  "t": "0123456789",  … 6 more characters', '  "z": 1', "}" })
end)

test("a string that is an item of an array with more characters than the limit keeps its comma before the marker when another item follows", function()
  assert_formats_with_small_limits('["0123456789abcdef",2]', { "[", '  "0123456789",  … 6 more characters', "  2", "]" })
end)

--- What follows the shown part of the cut string `value` on its line, in
--- records where a sibling follows it, as a member's value and as an item of
--- an array, one and two levels deep, and the label a failure names it by.
---@param value string a string as written in JSON text
---@return { label: string, after_shown_part: string }[]
local function lines_after_cut_string_before_a_sibling(value)
  ---@type { label: string, after_shown_part: string }[]
  local results = {}
  local shown_part = shown_part_of(value)
  for _, text in ipairs({
    '{"t":' .. value .. ',"z":1}',
    "[" .. value .. ",2]",
    '{"a":{"t":' .. value .. ',"z":1},"y":2}',
    "[[" .. value .. ",2],3]",
  }) do
    local label = vim.inspect(text) .. " with small limits"
    local lines = json_formatter.format(text, SMALL_LIMITS)
    local positions = positions_of_lines_holding(lines, shown_part)
    assert_eq(#positions, 1, label .. ", lines holding the shown part:")
    local line = lines[positions[1]]
    local _, quote_at = line:find(shown_part, 1, true)
    ---@cast quote_at -nil
    results[#results + 1] = { label = label, after_shown_part = line:sub(quote_at + 1) }
  end
  return results
end

test("a cut string's comma follows its closing quote with nothing between them", function()
  for _, value in ipairs(long_strings) do
    for _, cut in ipairs(lines_after_cut_string_before_a_sibling(value)) do
      assert_eq(cut.after_shown_part:sub(1, 1), ",", cut.label .. ", the byte after the closing quote:")
    end
  end
end)

test("exactly two spaces separate a cut string's comma from its marker", function()
  for _, value in ipairs(long_strings) do
    for _, cut in ipairs(lines_after_cut_string_before_a_sibling(value)) do
      assert_eq(cut.after_shown_part:sub(1, 3 + #"…"), ",  …", cut.label .. ", from the comma to the marker:")
    end
  end
end)

test("a cut string's marker is the last thing on its line, after the comma", function()
  for _, value in ipairs(long_strings) do
    for _, cut in ipairs(lines_after_cut_string_before_a_sibling(value)) do
      assert_match(cut.after_shown_part, "^,  … %d+ more characters$", cut.label .. ", after the closing quote:")
    end
  end
end)

test("a cut string that is the last item a cut array shows keeps its marker after its comma, and the array's marker line follows", function()
  assert_formats_with_small_limits('["a","b","0123456789abcdef","d","e"]', {
    "[",
    '  "a",',
    '  "b",',
    '  "0123456789",  … 6 more characters',
    "  … 2 more items",
    "]",
  })
end)

--- Records holding one cut array, one and two levels deep, whose last shown
--- item is the long string `value`, each with the indentation of that
--- array's items.
---@param value string a string of single-byte characters as written in JSON text
---@return { text: string, item_indentation: string }[]
local function records_with_a_cut_string_as_last_shown_item(value)
  return {
    { text = '["a","b",' .. value .. ',"d","e"]', item_indentation = "  " },
    { text = '{"h":["a","b",' .. value .. ',"d","e"],"z":1}', item_indentation = "    " },
    { text = '[["a","b",' .. value .. ',"d","e"],1]', item_indentation = "    " },
  }
end

test("a cut string's marker and the array's marker are on consecutive lines, one marker on each", function()
  for _, value in ipairs(long_strings) do
    for _, record in ipairs(records_with_a_cut_string_as_last_shown_item(value)) do
      local label = vim.inspect(record.text) .. " with small limits"
      local lines = json_formatter.format(record.text, SMALL_LIMITS)
      local positions = positions_of_lines_holding(lines, "…")
      assert_eq(#positions, 2, label .. ", lines holding a marker:")
      assert_eq(positions[2], positions[1] + 1, label .. ", the position of the array's marker line:")
      local characters_left_out = #value - 2 - SMALL_LIMITS.string_characters
      assert_eq(
        lines[positions[1]],
        record.item_indentation .. shown_part_of(value) .. ",  … " .. characters_left_out .. " more characters",
        label .. ", the cut string's line:"
      )
      assert_eq(lines[positions[2]], record.item_indentation .. "… 2 more items", label .. ", the array's marker line:")
    end
  end
end)

test("a cut string shown before other items of a cut array has its marker on its own line and the items after it are laid out as usual", function()
  assert_formats_with_small_limits('["0123456789abcdef","b","c","d","e"]', {
    "[",
    '  "0123456789",  … 6 more characters',
    '  "b",',
    '  "c",',
    "  … 2 more items",
    "]",
  })
  assert_formats_with_small_limits('["a","0123456789abcdef","c","d","e"]', {
    "[",
    '  "a",',
    '  "0123456789",  … 6 more characters',
    '  "c",',
    "  … 2 more items",
    "]",
  })
end)

test("a long string among the items an array leaves out is not shown and has no marker", function()
  assert_formats_with_small_limits('[1,2,3,"0123456789abcdef"]', { "[", "  1,", "  2,", "  3,", "  … 1 more item", "]" })
  assert_formats_with_small_limits('[1,2,3,"0123456789abcdef",5]', { "[", "  1,", "  2,", "  3,", "  … 2 more items", "]" })
end)

test("a key with more characters than the limit is cut as a string is, and its marker follows the line's comma", function()
  assert_formats_with_small_limits('{"0123456789abcdef":1,"b":2}', {
    "{",
    '  "0123456789": 1,  … 6 more characters',
    '  "b": 2',
    "}",
  })
end)

test("a cut key of the last member has its marker at the end of the member's line, which has no comma", function()
  assert_formats_with_small_limits('{"0123456789abcdef":1}', { "{", '  "0123456789": 1  … 6 more characters', "}" })
end)

test("a cut key whose value is an object or array has its marker after the opening bracket", function()
  assert_formats_with_small_limits('{"0123456789abcdef":[1],"b":2}', {
    "{",
    '  "0123456789": [  … 6 more characters',
    "    1",
    "  ],",
    '  "b": 2',
    "}",
  })
  assert_formats_with_small_limits('{"0123456789abcdef":{"c":1},"b":2}', {
    "{",
    '  "0123456789": {  … 6 more characters',
    '    "c": 1',
    "  },",
    '  "b": 2',
    "}",
  })
  assert_formats_with_small_limits('{"0123456789abcdef":[],"b":2}', { "{", '  "0123456789": [],  … 6 more characters', '  "b": 2', "}" })
  assert_formats_with_small_limits('{"0123456789abcdef":{}}', { "{", '  "0123456789": {}  … 6 more characters', "}" })
end)

test("a cut key and its cut string value each keep a marker on their line, the key's first", function()
  assert_formats_with_small_limits('{"0123456789abcdef":"0123456789XYZ","b":2}', {
    "{",
    '  "0123456789": "0123456789",  … 6 more characters  … 3 more characters',
    '  "b": 2',
    "}",
  })
  assert_formats_with_small_limits('{"0123456789abcdef":"0123456789XYZ"}', {
    "{",
    '  "0123456789": "0123456789"  … 6 more characters  … 3 more characters',
    "}",
  })
end)

test("on every line, the markers are as many as the strings cut on it", function()
  ---@type { text: string, markers_per_line: integer[] }[]
  local records = {
    { text = '{"0123456789abcdef":"x","b":"0123456789XYZ"}', markers_per_line = { 0, 1, 1, 0 } },
    { text = '{"a":{"0123456789abcdef":"0123456789XYZ","z":1},"y":2}', markers_per_line = { 0, 0, 2, 0, 0, 0, 0 } },
    { text = '[{"0123456789abcdef":"0123456789XYZ"},2]', markers_per_line = { 0, 0, 2, 0, 0, 0 } },
  }
  for _, record in ipairs(records) do
    ---@type integer[]
    local markers_per_line = {}
    for _, line in ipairs((json_formatter.format(record.text, SMALL_LIMITS))) do
      local _, markers = line:gsub("…", "")
      markers_per_line[#markers_per_line + 1] = markers
    end
    assert_deep_eq(markers_per_line, record.markers_per_line, vim.inspect(record.text) .. " with small limits, markers per line:")
  end
end)

test("a record whose key and string value are both cut reports two trimmed places", function()
  assert_reports_trimmed_places('{"0123456789abcdef":"0123456789XYZ","b":2}', SMALL_LIMITS, 2)
end)

--- Records holding an array of exactly as many items as the small limits
--- allow as a member's value or as an item of another array, each with the
--- lines it formats to, as without limits.
---@type { text: string, expected: string[] }[]
local records_with_arrays_of_exactly_the_limit = {
  { text = '{"h":[1,2,3],"z":1}', expected = { "{", '  "h": [', "    1,", "    2,", "    3", "  ],", '  "z": 1', "}" } },
  {
    text = '{"a":{"b":[1,2,3]},"z":[]}',
    expected = { "{", '  "a": {', '    "b": [', "      1,", "      2,", "      3", "    ]", "  },", '  "z": []', "}" },
  },
  { text = "[[1,2,3],1]", expected = { "[", "  [", "    1,", "    2,", "    3", "  ],", "  1", "]" } },
  { text = "[1,[1,2,3]]", expected = { "[", "  1,", "  [", "    1,", "    2,", "    3", "  ]", "]" } },
}

test("an array that is the whole record with exactly as many items as the limit is shown whole, with no marker", function()
  assert_formats_with_small_limits("[1,2,3]", { "[", "  1,", "  2,", "  3", "]" })
end)

test("an array that is a member's value or an item of another array with exactly as many items as the limit is shown whole, with no marker", function()
  for _, record in ipairs(records_with_arrays_of_exactly_the_limit) do
    assert_formats_with_small_limits(record.text, record.expected)
  end
end)

--- Records holding one array with one item more than the small limits allow,
--- as the whole record, as a member's value and as an item of another array,
--- each with the lines it formats to: the limit's items, then a marker line
--- for the one left out, indented as those items are.
---@type { text: string, expected: string[] }[]
local records_with_one_item_more_than_the_limit = {
  { text = "[1,2,3,4]", expected = { "[", "  1,", "  2,", "  3,", "  … 1 more item", "]" } },
  {
    text = '{"h":[1,2,3,4],"z":1}',
    expected = { "{", '  "h": [', "    1,", "    2,", "    3,", "    … 1 more item", "  ],", '  "z": 1', "}" },
  },
  { text = "[[1,2,3,4],1]", expected = { "[", "  [", "    1,", "    2,", "    3,", "    … 1 more item", "  ],", "  1", "]" } },
}

test("an array with one item more than the limit shows the limit's items and a marker line for the one left out", function()
  for _, record in ipairs(records_with_one_item_more_than_the_limit) do
    assert_formats_with_small_limits(record.text, record.expected)
  end
end)

test("no marker states that zero items were left out", function()
  ---@type string[]
  local texts = { "[1,2,3]" }
  vim.list_extend(texts, texts_of(records_with_arrays_of_exactly_the_limit))
  vim.list_extend(texts, texts_of(records_with_one_item_more_than_the_limit))
  vim.list_extend(texts, records_with_short_arrays)
  assert_no_marker_states_zero_left_out(texts)
end)

--- Records holding a string of exactly as many characters as the small
--- limits allow as a member's value, as an item of an array and as a key,
--- each with the lines it formats to, as without limits.
---@type { text: string, expected: string[] }[]
local records_with_strings_of_exactly_the_limit = {
  { text = '{"t":"0123456789"}', expected = { "{", '  "t": "0123456789"', "}" } },
  { text = '{"t":"0123456789","z":1}', expected = { "{", '  "t": "0123456789",', '  "z": 1', "}" } },
  { text = '["0123456789"]', expected = { "[", '  "0123456789"', "]" } },
  { text = '["0123456789",2]', expected = { "[", '  "0123456789",', "  2", "]" } },
  { text = '{"0123456789":1}', expected = { "{", '  "0123456789": 1', "}" } },
  { text = '{"0123456789":1,"b":2}', expected = { "{", '  "0123456789": 1,', '  "b": 2', "}" } },
  { text = '{"0123456789":[]}', expected = { "{", '  "0123456789": []', "}" } },
  { text = '{"0123456789":"0123456789"}', expected = { "{", '  "0123456789": "0123456789"', "}" } },
  {
    text = '{"a":{"t":"0123456789","z":1},"y":2}',
    expected = { "{", '  "a": {', '    "t": "0123456789",', '    "z": 1', "  },", '  "y": 2', "}" },
  },
  { text = '[["0123456789",2],3]', expected = { "[", "  [", '    "0123456789",', "    2", "  ],", "  3", "]" } },
  { text = '{"a":{"0123456789":1}}', expected = { "{", '  "a": {', '    "0123456789": 1', "  }", "}" } },
}

test("a string that is the whole record with exactly as many characters as the limit is shown whole, with no marker", function()
  assert_formats_with_small_limits('"0123456789"', { '"0123456789"' })
end)

test("a string that is a member's value, an item of an array or a key with exactly as many characters as the limit is shown whole, with no marker", function()
  for _, record in ipairs(records_with_strings_of_exactly_the_limit) do
    assert_formats_with_small_limits(record.text, record.expected)
  end
end)

--- Records holding one string with one character more than the small limits
--- allow, as the whole record, as a member's value, as an item of an array
--- and as a key, each with the lines it formats to: the cut string's line
--- ends in two spaces and a marker for the one character left out.
---@type { text: string, expected: string[] }[]
local records_with_one_character_more_than_the_limit = {
  { text = '"0123456789a"', expected = { '"0123456789"  … 1 more character' } },
  { text = '{"t":"0123456789a"}', expected = { "{", '  "t": "0123456789"  … 1 more character', "}" } },
  { text = '{"t":"0123456789a","z":1}', expected = { "{", '  "t": "0123456789",  … 1 more character', '  "z": 1', "}" } },
  { text = '["0123456789a"]', expected = { "[", '  "0123456789"  … 1 more character', "]" } },
  { text = '["0123456789a",2]', expected = { "[", '  "0123456789",  … 1 more character', "  2", "]" } },
  { text = '{"0123456789a":1}', expected = { "{", '  "0123456789": 1  … 1 more character', "}" } },
  { text = '{"0123456789a":1,"b":2}', expected = { "{", '  "0123456789": 1,  … 1 more character', '  "b": 2', "}" } },
  {
    text = '{"a":{"t":"0123456789a","z":1},"y":2}',
    expected = { "{", '  "a": {', '    "t": "0123456789",  … 1 more character', '    "z": 1', "  },", '  "y": 2', "}" },
  },
  {
    text = '[["0123456789a",2],3]',
    expected = { "[", "  [", '    "0123456789",  … 1 more character', "    2", "  ],", "  3", "]" },
  },
}

test("a string with one character more than the limit, as the whole record, a member's value, an item of an array or a key, shows the limit's characters, closed with a quote, and a marker for the one left out", function()
  for _, record in ipairs(records_with_one_character_more_than_the_limit) do
    assert_formats_with_small_limits(record.text, record.expected)
  end
end)

test("no marker states that zero characters were left out", function()
  ---@type string[]
  local texts = { '"0123456789"' }
  vim.list_extend(texts, texts_of(records_with_strings_of_exactly_the_limit))
  vim.list_extend(texts, texts_of(records_with_one_character_more_than_the_limit))
  vim.list_extend(texts, records_with_short_strings)
  assert_no_marker_states_zero_left_out(texts)
end)

test("an array that is an item of a cut array is cut by its own count, its marker line indented as its own items are, and the array holding it goes on counting where it was", function()
  assert_formats_with_small_limits("[[1,2,3,4,5],[1,2],3,4]", {
    "[",
    "  [",
    "    1,",
    "    2,",
    "    3,",
    "    … 2 more items",
    "  ],",
    "  [",
    "    1,",
    "    2",
    "  ],",
    "  3,",
    "  … 1 more item",
    "]",
  })
end)

test("an array that is a member's value inside an item of an array is cut by the same rule, its marker line indented as its own items are", function()
  assert_formats_with_small_limits('[{"a":[1,2,3,4]}]', {
    "[",
    "  {",
    '    "a": [',
    "      1,",
    "      2,",
    "      3,",
    "      … 1 more item",
    "    ]",
    "  }",
    "]",
  })
end)

test("a long array that is an item, first, second or third, does not shorten the array holding it, which still shows its first three items", function()
  assert_formats_with_small_limits("[[1,2,3,4,5],2,3,4,5]", {
    "[",
    "  [",
    "    1,",
    "    2,",
    "    3,",
    "    … 2 more items",
    "  ],",
    "  2,",
    "  3,",
    "  … 2 more items",
    "]",
  })
  assert_formats_with_small_limits("[1,[1,2,3,4,5],3,4,5]", {
    "[",
    "  1,",
    "  [",
    "    1,",
    "    2,",
    "    3,",
    "    … 2 more items",
    "  ],",
    "  3,",
    "  … 2 more items",
    "]",
  })
  assert_formats_with_small_limits("[1,2,[1,2,3,4,5],4,5]", {
    "[",
    "  1,",
    "  2,",
    "  [",
    "    1,",
    "    2,",
    "    3,",
    "    … 2 more items",
    "  ],",
    "  … 2 more items",
    "]",
  })
end)

test("an array at three levels of nesting is cut by the same rule, and each array holding it is cut by its own count", function()
  assert_formats_with_small_limits("[[[1,2,3,4,5],2,3,4,5],2,3,4,5]", {
    "[",
    "  [",
    "    [",
    "      1,",
    "      2,",
    "      3,",
    "      … 2 more items",
    "    ],",
    "    2,",
    "    3,",
    "    … 2 more items",
    "  ],",
    "  2,",
    "  3,",
    "  … 2 more items",
    "]",
  })
end)

test("an object that is the whole record, with more members than the items limit, shows every member, with no marker", function()
  assert_formats_with_small_limits('{"a":1,"b":2,"c":3,"d":4,"e":5}', {
    "{",
    '  "a": 1,',
    '  "b": 2,',
    '  "c": 3,',
    '  "d": 4,',
    '  "e": 5',
    "}",
  })
end)

test("an object that is a member's value, with more members than the items limit, shows every member, with no marker", function()
  assert_formats_with_small_limits('{"o":{"a":1,"b":2,"c":3,"d":4,"e":5},"z":1}', {
    "{",
    '  "o": {',
    '    "a": 1,',
    '    "b": 2,',
    '    "c": 3,',
    '    "d": 4,',
    '    "e": 5',
    "  },",
    '  "z": 1',
    "}",
  })
end)

test("an object's members are not items of the array holding it, so an array of three items whose first is an object of four members is not cut", function()
  assert_formats_with_small_limits('[{"a":1,"b":2,"c":3,"d":4},2,3]', {
    "[",
    "  {",
    '    "a": 1,',
    '    "b": 2,',
    '    "c": 3,',
    '    "d": 4',
    "  },",
    "  2,",
    "  3",
    "]",
  })
end)

test("an object that is a shown item of a cut array, first, second or third, shows every member", function()
  assert_formats_with_small_limits('[{"a":1,"b":2,"c":3,"d":4},2,3,4,5]', {
    "[",
    "  {",
    '    "a": 1,',
    '    "b": 2,',
    '    "c": 3,',
    '    "d": 4',
    "  },",
    "  2,",
    "  3,",
    "  … 2 more items",
    "]",
  })
  assert_formats_with_small_limits('[1,{"a":1,"b":2,"c":3,"d":4},3,4,5]', {
    "[",
    "  1,",
    "  {",
    '    "a": 1,',
    '    "b": 2,',
    '    "c": 3,',
    '    "d": 4',
    "  },",
    "  3,",
    "  … 2 more items",
    "]",
  })
  assert_formats_with_small_limits('[1,2,{"a":1,"b":2,"c":3,"d":4},4,5]', {
    "[",
    "  1,",
    "  2,",
    "  {",
    '    "a": 1,',
    '    "b": 2,',
    '    "c": 3,',
    '    "d": 4',
    "  },",
    "  … 2 more items",
    "]",
  })
end)

test("no object gets a marker line, however many members it has and wherever it is", function()
  for _, text in ipairs({
    '{"a":{"o":{"a":1,"b":2,"c":3,"d":4,"e":5}}}',
    '[[{"a":1,"b":2,"c":3,"d":4}]]',
  }) do
    assert_deep_eq(positions_of_lines_holding((json_formatter.format(text, SMALL_LIMITS)), "…"), {}, vim.inspect(text) .. " with small limits, lines holding a marker:")
  end
end)

--- Records holding one cut array whose hidden items hold nesting, objects of
--- several members, brackets, braces or commas inside strings, escapes or
--- whitespace, each with the lines it formats to with the small limits and,
--- when the cut array is a member's value, that member's key.
---@type { text: string, member: string?, expected: string[] }[]
local records_with_hidden_items_of_every_kind = {
  {
    text = '[1,2,3,{"a":[1,2,{"b":"],[,}{"}]},"x,y]",[[],[{}]],"\\"],"]',
    expected = { "[", "  1,", "  2,", "  3,", "  … 4 more items", "]" },
  },
  {
    text = "[1, 2, 3 , 4 , [5, 6] ]",
    expected = { "[", "  1,", "  2,", "  3,", "  … 2 more items", "]" },
  },
  {
    text = "[[1],[2],[3],[4],[5],[6]]",
    expected = {
      "[",
      "  [",
      "    1",
      "  ],",
      "  [",
      "    2",
      "  ],",
      "  [",
      "    3",
      "  ],",
      "  … 3 more items",
      "]",
    },
  },
  {
    text = "[[],{},[],{},[]]",
    expected = { "[", "  [],", "  {},", "  [],", "  … 2 more items", "]" },
  },
  {
    text = '[1,2,3,"path\\\\",5,6]',
    expected = { "[", "  1,", "  2,", "  3,", "  … 3 more items", "]" },
  },
  {
    text = '{"h":[1,2,3,"]",{"x":[4]}],"z":1}',
    member = "h",
    expected = {
      "{",
      '  "h": [',
      "    1,",
      "    2,",
      "    3,",
      "    … 2 more items",
      "  ],",
      '  "z": 1',
      "}",
    },
  },
  {
    text = '[1,2,3,{"a":1,"b":2},5]',
    expected = { "[", "  1,", "  2,", "  3,", "  … 2 more items", "]" },
  },
  {
    text = '[1,2,3,[{"a":"}","b":2}],5]',
    expected = { "[", "  1,", "  2,", "  3,", "  … 2 more items", "]" },
  },
}

test("hidden items count once each in the marker, whatever they hold, and the cut array's own closing bracket and its siblings follow", function()
  for _, record in ipairs(records_with_hidden_items_of_every_kind) do
    assert_formats_with_small_limits(record.text, record.expected)
  end
end)

test("the items a cut array shows plus the count in its marker equal its items as the built-in decoder counts them", function()
  for _, record in ipairs(records_with_hidden_items_of_every_kind) do
    local label = vim.inspect(record.text) .. " with small limits"
    local lines = json_formatter.format(record.text, SMALL_LIMITS)
    local marker_positions = positions_of_lines_holding(lines, "…")
    assert_eq(#marker_positions, 1, label .. ", lines holding a marker:")
    local left_out = lines[marker_positions[1]]:match("^%s*… (%d+) more items?$")
    assert_eq(type(left_out), "string", label .. ", a count in " .. vim.inspect(lines[marker_positions[1]]) .. ":")
    ---@cast left_out -nil
    local value = vim.json.decode(record.text)
    ---@type unknown[]
    local items = record.member and value[record.member] or value
    assert_eq(SMALL_LIMITS.array_items + tonumber(left_out), #items, label .. ", items shown plus items left out:")
  end
end)

--- Runs `action` with the garbage collector stopped and returns how much the
--- heap grew meanwhile; the collector is restarted before returning, whether
--- or not `action` raised. It asserts nothing itself, since an assert raises
--- and would leave the collector stopped. Compiled code can drop a string it
--- never uses, so the JIT is off while measuring, and the code earlier cases
--- compiled is flushed.
---@param action fun()
---@return boolean has_returned
---@return string error_text `tostring` of what `action` raised ("nil" when it returned)
---@return number heap_growth_kilobytes
local function heap_growth_while(action)
  jit.off()
  jit.flush()
  collectgarbage("collect")
  collectgarbage("stop")
  local heap_before = collectgarbage("count")
  local has_returned, error_value = pcall(action)
  local heap_after = collectgarbage("count")
  collectgarbage("restart") -- finally: always restart
  jit.on()
  return has_returned, tostring(error_value), heap_after - heap_before
end

--- Whether the garbage collector is running. lua_ls's LuaJIT runtime lacks
--- "isrunning", which LuaJIT 2.1 has.
---@return boolean
local function is_collector_running()
  ---@diagnostic disable-next-line: param-type-mismatch
  return collectgarbage("isrunning") --[[@as boolean]]
end

test("the measure of heap growth stops the collector while it measures, sees what is allocated and restarts the collector when what it measures raises", function()
  ---@type boolean?
  local was_collector_running = nil
  local has_returned, _, heap_growth_kilobytes = heap_growth_while(function()
    was_collector_running = is_collector_running()
    local _ = ("x"):rep(512 * 1024)
    error("raised on purpose")
  end)
  assert_eq(has_returned, false, "the measured function raised:")
  assert_eq(was_collector_running, false, "the collector was running while measuring:")
  assert_eq(heap_growth_kilobytes >= 512, true, "the heap grew by at least the 512 KB allocated: " .. heap_growth_kilobytes .. " KB;")
  assert_eq(is_collector_running(), true, "the collector is running again:")
end)

--- Formats `text` while the heap growth is measured, asserts that the
--- formatter returned, and returns the growth; what the formatter allocates
--- counts whether or not its lines are kept.
---@param text string the JSON text of one record
---@param limits JsonTrimLimits? nil shows everything
---@param label string names the record and its limits in a failure
---@return number heap_growth_kilobytes
local function heap_growth_formatting(text, limits, label)
  local has_returned, error_text, heap_growth_kilobytes = heap_growth_while(function()
    json_formatter.format(text, limits)
  end)
  assert_eq(has_returned, true, label .. " raised: " .. error_text)
  return heap_growth_kilobytes
end

--- How many items the large record of point 31 hides, and the most its
--- formatting with limits may allocate beyond the record hiding one item.
--- Measured: 0.2 to 0.3 KB more for 100,000 hidden items, against about
--- 127,000 KB to format that record whole.
local MANY_HIDDEN_ITEMS = 100000
local HEAP_GROWTH_BOUND_KILOBYTES = 64

--- An array of objects that, with the small limits, shows its first items
--- and hides `hidden_items` more. Each item has a realistic shape: an object
--- of three members, one a nested array and one a long string holding
--- brackets and braces. The string starts with the item's position, so its
--- first characters differ from item to item and a cut or a copy of it is a
--- new string, not one already interned.
---@param hidden_items integer
---@return string record the record as JSON text
local function record_hiding(hidden_items)
  ---@type string[]
  local items = {}
  for position = 1, SMALL_LIMITS.array_items + hidden_items do
    items[position] = '{"id":' .. position .. ',"tags":["a","b"],"text":"' .. position .. ' is a long [string], {x}"}'
  end
  return "[" .. table.concat(items, ",") .. "]"
end

local record_hiding_one_item = record_hiding(1)
local record_hiding_many_items = record_hiding(MANY_HIDDEN_ITEMS)

test("formatting with limits a record whose array hides 100,000 items allocates at most 64 KB more than the same record hiding one item, far less than formatting it whole", function()
  local one_growth = heap_growth_formatting(record_hiding_one_item, SMALL_LIMITS, "the record hiding one item with small limits")
  local many_growth = heap_growth_formatting(record_hiding_many_items, SMALL_LIMITS, "the record hiding 100,000 items with small limits")
  local whole_growth = heap_growth_formatting(record_hiding_many_items, nil, "the record hiding 100,000 items without limits")
  assert_eq(
    many_growth - one_growth <= HEAP_GROWTH_BOUND_KILOBYTES,
    true,
    "heap growth with small limits, 100,000 hidden items against one: " .. many_growth .. " KB against " .. one_growth .. " KB;"
  )
  assert_eq(
    whole_growth >= 1000 * HEAP_GROWTH_BOUND_KILOBYTES,
    true,
    "heap growth formatting the record hiding 100,000 items whole is far above the bound: " .. whole_growth .. " KB;"
  )
end)

test("a record whose array hides 100,000 objects gives with limits the same lines as the same record hiding one, apart from the count in the marker", function()
  local one_lines = json_formatter.format(record_hiding_one_item, SMALL_LIMITS)
  assert_eq(one_lines[#one_lines - 1], "  … 1 more item", "the record hiding one item with small limits, the marker line:")
  local expected = vim.deepcopy(one_lines)
  expected[#expected - 1] = "  … 100,000 more items"
  assert_formats_with_small_limits(record_hiding_many_items, expected, "the record hiding " .. MANY_HIDDEN_ITEMS .. " items")
end)

test("long strings among the hidden items add nothing to the trimmed places", function()
  local _, one_trimmed_places = json_formatter.format(record_hiding_one_item, SMALL_LIMITS)
  local _, many_trimmed_places = json_formatter.format(record_hiding_many_items, SMALL_LIMITS)
  assert_eq(many_trimmed_places, one_trimmed_places, "trimmed places with small limits, 100,000 hidden items against one:")
end)

--- Asserts that the string `value`, `bytes` long as written, formats with
--- the small limits to the one line `expected` as the whole record, and to
--- `expected` after its key as a member's value.
---@param value string a string as written in JSON text
---@param bytes integer the length of `value` in bytes, counted by hand
---@param expected string the line `value` gives as the whole record
local function assert_string_formats_with_small_limits(value, bytes, expected)
  assert_bytes_as_written(value, bytes)
  assert_formats_with_small_limits(value, { expected })
  assert_formats_with_small_limits('{"t":' .. value .. "}", { "{", '  "t": ' .. expected, "}" })
end

--- Asserts that the string `value`, `bytes` long as written, is shown whole
--- with the small limits, with no marker and no trimmed place, as the whole
--- record and as a member's value.
---@param value string a string as written in JSON text
---@param bytes integer the length of `value` in bytes, counted by hand
local function assert_string_shown_whole_with_small_limits(value, bytes)
  assert_string_formats_with_small_limits(value, bytes, value)
  assert_reports_trimmed_places(value, SMALL_LIMITS, 0)
  assert_reports_trimmed_places('{"t":' .. value .. "}", SMALL_LIMITS, 0)
end

test("a cut that falls inside an escape shows the whole escape, a \\n, a \\u escape or an escaped quote, then the closing quote and the marker", function()
  assert_string_formats_with_small_limits('"012345678\\nabc"', 16, '"012345678\\n"  … 3 more characters')
  assert_string_formats_with_small_limits('"012345678\\u00e9abc"', 20, '"012345678\\u00e9"  … 3 more characters')
  assert_string_formats_with_small_limits('"012345678\\"abc"', 16, '"012345678\\""  … 3 more characters')
end)

test("an escape that ends exactly at the characters limit is shown whole and the cut follows it", function()
  assert_string_formats_with_small_limits('"01234567\\nabc"', 15, '"01234567\\n"  … 3 more characters')
end)

test("escapes left out are counted in the marker as the characters they are written with", function()
  assert_string_formats_with_small_limits('"0123456789\\n\\u00e9x"', 21, '"0123456789"  … 9 more characters')
end)

test("a string whose last escape, kept whole, uses up the rest of it is shown whole, with no marker and no trimmed place", function()
  assert_string_shown_whole_with_small_limits('"012345678\\\\"', 13)
  assert_string_shown_whole_with_small_limits('"012345678\\u00e9"', 17)
end)

test("the shown part of a cut string never ends in a backslash that would escape its closing quote", function()
  ---@type { text: string, bytes: integer }[]
  local strings_cut_near_an_escaped_backslash = {
    { text = '"012345678\\\\abc"', bytes = 16 },
    { text = '"01234567\\\\\\\\abc"', bytes = 17 },
    { text = '"' .. ("\\\\"):rep(6) .. '"', bytes = 14 },
    { text = '"0' .. ("\\\\"):rep(6) .. '"', bytes = 15 },
    { text = '"012345678\\\\\\"abc"', bytes = 18 },
  }
  for _, value in ipairs(strings_cut_near_an_escaped_backslash) do
    assert_bytes_as_written(value.text, value.bytes)
    for _, cut in ipairs(lines_of_cut_string(value.text)) do
      local shown = shown_part_and_left_out(cut)
      assert_eq(#shown:match("\\*$") % 2, 0, cut.label .. ", backslashes ending the shown part:")
    end
  end
end)

test("a cut that falls on a multi-byte character shows the whole character, then the closing quote and the marker", function()
  assert_string_formats_with_small_limits('"012345678éabc"', 16, '"012345678é"  … 3 more characters')
  assert_string_formats_with_small_limits('"012345678✓abc"', 17, '"012345678✓"  … 3 more characters')
  assert_string_formats_with_small_limits('"012345678😀abc😀"', 22, '"012345678😀"  … 4 more characters')
end)

test("multi-byte characters before the cut count one character each, so ten characters are shown in thirteen bytes", function()
  assert_string_formats_with_small_limits('"0123éé789éabc"', 18, '"0123éé789é"  … 3 more characters')
end)

test("multi-byte characters left out are counted in the marker one character each, not one per byte", function()
  assert_string_formats_with_small_limits('"0123456789ééé"', 18, '"0123456789"  … 3 more characters')
end)

test("a string of ten two-byte characters, exactly the characters limit, is shown whole, with no marker", function()
  assert_string_formats_with_small_limits('"éééééééééé"', 22, '"éééééééééé"')
end)

--- Whether `text` is valid UTF-8: every character is a lead byte followed
--- by as many continuation bytes as it announces, and nothing else.
---@param text string
---@return boolean
local function is_valid_utf8(text)
  local position = 1
  while position <= #text do
    local lead = text:byte(position)
    local width = lead < 0x80 and 1 or lead < 0xC2 and 0 or lead < 0xE0 and 2 or lead < 0xF0 and 3 or lead < 0xF5 and 4 or 0
    if width == 0 then
      return false
    end
    for continuation_at = position + 1, position + width - 1 do
      local byte = text:byte(continuation_at)
      if not byte or byte < 0x80 or byte > 0xBF then
        return false
      end
    end
    position = position + width
  end
  return true
end

test("the shown part of a cut string holding multi-byte characters is valid UTF-8 and exactly the limit's characters", function()
  ---@type { text: string, bytes: integer }[]
  local strings_with_multi_byte_characters = {
    { text = '"012345678漢abc"', bytes = 17 },
    { text = '"' .. ("é"):rep(12) .. '"', bytes = 26 },
    { text = '"' .. ("漢"):rep(12) .. '"', bytes = 38 },
    { text = '"' .. ("😀"):rep(12) .. '"', bytes = 50 },
  }
  for _, value in ipairs(strings_with_multi_byte_characters) do
    assert_bytes_as_written(value.text, value.bytes)
    for _, cut in ipairs(lines_of_cut_string(value.text)) do
      local shown = shown_part_and_left_out(cut)
      assert_eq(is_valid_utf8(shown), true, cut.label .. ", the shown part " .. vim.inspect(shown) .. " is valid UTF-8:")
      local _, characters = shown:gsub("[^\128-\191]", "")
      assert_eq(characters, SMALL_LIMITS.string_characters, cut.label .. ", characters in the shown part:")
    end
  end
end)

--- An array of single-digit items that is the whole record and, with the
--- small limits, shows its first items and hides `hidden_items` more, as
--- JSON text. Two bytes an item, so millions of items stay cheap to build.
---@param hidden_items integer
---@return string record
local function record_of_digits_hiding(hidden_items)
  return "[" .. ("0,"):rep(SMALL_LIMITS.array_items + hidden_items - 1) .. "0]"
end

--- Asserts that the array of digits hiding `hidden_items` formats with the
--- small limits to its shown items, the line `marker_line` and its closing
--- bracket; a failure names the count, since the record is too long to
--- print.
---@param hidden_items integer
---@param marker_line string the marker line, indentation included
local function assert_marker_line_of_array_hiding(hidden_items, marker_line)
  assert_formats_with_small_limits(
    record_of_digits_hiding(hidden_items),
    { "[", "  0,", "  0,", "  0,", marker_line, "]" },
    "an array of digits hiding " .. hidden_items .. " items"
  )
end

--- Asserts that a string that is the whole record and leaves out
--- `left_out` characters after `0123456789` formats with the small limits
--- to the one line `line`; a failure names the count.
---@param left_out integer
---@param line string the line the string gives, its marker included
local function assert_line_of_string_leaving_out(left_out, line)
  assert_formats_with_small_limits('"0123456789' .. ("x"):rep(left_out) .. '"', { line }, "a string leaving out " .. left_out .. " characters")
end

test("the count in a cut array's marker has no comma below a thousand and one from a thousand: 999, 1,000 and 1,001 items left out", function()
  assert_marker_line_of_array_hiding(999, "  … 999 more items")
  assert_marker_line_of_array_hiding(1000, "  … 1,000 more items")
  assert_marker_line_of_array_hiding(1001, "  … 1,001 more items")
end)

test("the count in a cut array's marker has a comma between every group of three digits: 1,000,000 and 12,345,678 items left out", function()
  assert_marker_line_of_array_hiding(1000000, "  … 1,000,000 more items")
  assert_marker_line_of_array_hiding(12345678, "  … 12,345,678 more items")
end)

test("the count in a cut string's marker is grouped in threes with commas: 37,907 characters left out", function()
  assert_line_of_string_leaving_out(37907, '"0123456789"  … 37,907 more characters')
end)

test("a count of three or six digits, 100 or 100,000, starts with no comma, in a cut array's marker and in a cut string's", function()
  assert_marker_line_of_array_hiding(100, "  … 100 more items")
  assert_marker_line_of_array_hiding(100000, "  … 100,000 more items")
  assert_line_of_string_leaving_out(100, '"0123456789"  … 100 more characters')
  assert_line_of_string_leaving_out(100000, '"0123456789"  … 100,000 more characters')
end)

test("an array with exactly one item left out has the marker line `… 1 more item`, in the singular", function()
  assert_formats_with_small_limits("[1,2,3,4]", { "[", "  1,", "  2,", "  3,", "  … 1 more item", "]" })
end)

test("a string with exactly one character left out reads `… 1 more character`, in the singular", function()
  assert_formats_with_small_limits('"0123456789a"', { '"0123456789"  … 1 more character' })
end)

test("a count of two takes the plural: `… 2 more items` and `… 2 more characters`", function()
  assert_formats_with_small_limits("[1,2,3,4,5]", { "[", "  1,", "  2,", "  3,", "  … 2 more items", "]" })
  assert_formats_with_small_limits('"0123456789ab"', { '"0123456789"  … 2 more characters' })
end)

test("only a count of exactly one is singular: 1,001 items or characters left out read `… 1,001 more items` and `… 1,001 more characters`", function()
  assert_marker_line_of_array_hiding(1001, "  … 1,001 more items")
  assert_line_of_string_leaving_out(1001, '"0123456789"  … 1,001 more characters')
end)

--- Records cut in more than one place with the small limits, each with the
--- trimmed places it reports: a cut key before a cut array, arrays cut at
--- three depths, and a cut key, a cut array and two cut strings.
---@type { text: string, trimmed_places: integer }[]
local records_cut_in_several_places = {
  { text = '{"0123456789abcdef":[1,2,3,4,5]}', trimmed_places = 2 },
  { text = "[[[1,2,3,4,5],2,3,4,5],2,3,4,5]", trimmed_places = 3 },
  { text = '{"0123456789a":[1,2,3,4],"z":["0123456789a","b","c","0123456789ab"]}', trimmed_places = 4 },
}

test("a cut array that is the whole record is one trimmed place", function()
  assert_reports_trimmed_places("[1,2,3,4,5]", SMALL_LIMITS, 1)
end)

test("each cut array and each cut string is one trimmed place, an array cut inside a shown item included", function()
  assert_reports_trimmed_places("[[1,2,3,4,5],[1,2],3,4]", SMALL_LIMITS, 2)
  assert_reports_trimmed_places('["a","b","0123456789abcdef","d","e"]', SMALL_LIMITS, 2)
end)

test("a long string and a long array among the hidden items are not trimmed places", function()
  assert_reports_trimmed_places('[1,2,3,"0123456789abcdef",[1,2,3,4,5]]', SMALL_LIMITS, 1)
end)

test("the trimmed places equal the markers in the lines, three and four places included", function()
  for _, record in ipairs(records_cut_in_several_places) do
    assert_reports_trimmed_places(record.text, SMALL_LIMITS, record.trimmed_places)
  end
end)

test("a record with nothing long reports no trimmed places with the small limits", function()
  for _, text in ipairs(records_with_short_arrays) do
    assert_reports_trimmed_places(text, SMALL_LIMITS, 0)
  end
  for _, text in ipairs(records_with_short_strings) do
    assert_reports_trimmed_places(text, SMALL_LIMITS, 0)
  end
end)

test("any record reports no trimmed places without limits, however long its arrays and strings", function()
  for _, record in ipairs(records_with_a_cut_array) do
    assert_reports_trimmed_places(record.text, nil, 0)
  end
  for _, text in ipairs(long_strings) do
    assert_reports_trimmed_places(text, nil, 0)
  end
  for _, record in ipairs(records_cut_in_several_places) do
    assert_reports_trimmed_places(record.text, nil, 0)
  end
end)

test("a blank record reports no trimmed places and no lines, with the small limits and without limits", function()
  for _, text in ipairs(blank_records) do
    assert_reports_trimmed_places(text, SMALL_LIMITS, 0)
    assert_formats_with_small_limits(text, {})
    assert_reports_trimmed_places(text, nil, 0)
    assert_formats(text, {})
  end
end)

test("a surrogate pair is never split: when the limit falls inside its first escape, both escapes are shown, then the closing quote and the marker", function()
  assert_string_formats_with_small_limits('"012345678\\ud83d\\ude00abc"', 26, '"012345678\\ud83d\\ude00"  … 3 more characters')
end)

test("a surrogate pair is never split: when the limit falls exactly between its two escapes, both are shown and the cut follows them", function()
  assert_string_formats_with_small_limits('"0123\\ud83d\\ude00abc"', 21, '"0123\\ud83d\\ude00"  … 3 more characters')
end)

test("a surrogate pair written with upper-case hexadecimal digits is kept together as well", function()
  assert_string_formats_with_small_limits('"012345678\\uD83D\\uDE00abc"', 26, '"012345678\\uD83D\\uDE00"  … 3 more characters')
  assert_string_formats_with_small_limits('"0123\\uD83D\\uDE00abc"', 21, '"0123\\uD83D\\uDE00"  … 3 more characters')
end)

test("a high surrogate not directly followed by a low one is an ordinary escape, and the cut follows it", function()
  assert_string_formats_with_small_limits('"0123\\ud83dabcdefghi"', 21, '"0123\\ud83d"  … 9 more characters')
  assert_string_formats_with_small_limits('"0123\\ud83d\\u00e9abc"', 21, '"0123\\ud83d"  … 9 more characters')
  assert_string_formats_with_small_limits('"0123\\ud83dabc\\ud83d\\ude00"', 27, '"0123\\ud83d"  … 15 more characters')
end)

test("two \\u escapes in a row that are not a surrogate pair are cut between them", function()
  assert_string_formats_with_small_limits('"0123\\u00e9\\u00e9abc"', 21, '"0123\\u00e9"  … 9 more characters')
end)

test("a string whose surrogate pair reaches its end leaves nothing out: it is shown whole, with no marker and no trimmed place", function()
  assert_string_shown_whole_with_small_limits('"012345678\\ud83d\\ude00"', 23)
  assert_string_shown_whole_with_small_limits('"0123\\ud83d\\ude00"', 18)
end)

test("wherever the limit falls on a surrogate pair, the shown part is at most eleven characters over the limit, keeps the pair whole, and adds up with the marker's count to the whole string", function()
  for zeros = 0, 12 do
    local value = '"' .. ("0"):rep(zeros) .. '\\ud83d\\ude00abc"'
    assert_bytes_as_written(value, zeros + 17)
    for _, cut in ipairs(lines_of_cut_string(value)) do
      local shown, left_out = shown_part_and_left_out(cut)
      assert_eq(#shown <= SMALL_LIMITS.string_characters + 11, true, cut.label .. ", the shown part " .. vim.inspect(shown) .. " is at most eleven characters over the limit:")
      local _, high_surrogates = shown:gsub("\\ud83d", "")
      local _, low_surrogates = shown:gsub("\\ude00", "")
      assert_eq(high_surrogates, low_surrogates, cut.label .. ", low surrogates against high ones in the shown part " .. vim.inspect(shown) .. ":")
      assert_eq(#shown + tonumber(left_out), #value - 2, cut.label .. ", characters shown and left out:")
    end
  end
end)

--- The byte position of the quote closing the string whose opening quote
--- is at byte `opening_quote_at` of `line`: the first quote after it that
--- is not part of an escape, the byte after a backslash belonging to the
--- escape (point 14); nil when the string never closes (points 38 and 75).
---@param line string a line as the formatter returns it
---@param opening_quote_at integer the byte position of the string's opening quote
---@return integer? closing_quote_at
local function closing_quote_of_string(line, opening_quote_at)
  local closing_quote_at = line:find('["\\]', opening_quote_at + 1)
  while closing_quote_at and line:sub(closing_quote_at, closing_quote_at) == "\\" do
    closing_quote_at = line:find('["\\]', closing_quote_at + 2)
  end
  return closing_quote_at
end

--- The byte positions of the `…` that stand outside strings in `line`, a
--- line the formatter returned. A string ends at the quote
--- `closing_quote_of_string` finds (point 14); a string that never closes
--- runs to the end of the line.
---@param line string
---@return integer[] positions
local function ellipses_outside_strings(line)
  ---@type integer[]
  local positions = {}
  local position = 1
  while true do
    local ellipsis_at = line:find("…", position, true)
    if not ellipsis_at then
      return positions
    end
    local quote_at = line:find('"', position, true)
    if not quote_at or ellipsis_at < quote_at then
      positions[#positions + 1] = ellipsis_at
      position = ellipsis_at + #"…"
    else
      -- Pass over the string the quote opens, up to its closing quote.
      local closing_quote_at = closing_quote_of_string(line, quote_at)
      if not closing_quote_at then
        return positions
      end
      position = closing_quote_at + 1
    end
  end
end

test("the `…` outside strings in a line are found by point 14's rule, so a `…` inside a string is not among them, after an escaped quote or before an escaped backslash and the closing quote alike", function()
  ---@type { line: string, positions: integer[] }[]
  local lines = {
    { line = '  "a…b",', positions = {} },
    { line = "  … 2 more items", positions = { 3 } },
    { line = '"\\"…\\""', positions = {} },
    { line = '"01234567\\\\"  … 6 more characters', positions = { 15 } },
    { line = '  "0123…45678": "x…01234567"  … 4 more characters  … 3 more characters', positions = { 35, 58 } },
    { line = '"ab…', positions = {} },
  }
  for _, case in ipairs(lines) do
    assert_deep_eq(ellipses_outside_strings(case.line), case.positions, vim.inspect(case.line) .. ", positions of `…` outside strings:")
  end
end)

--- Records whose strings hold `…`, each with the trimmed places it reports
--- with the small limits and the `…` its lines keep inside strings: `…` in
--- shown strings, in a key, in cut strings before and after the cut, among
--- the hidden items, in strings that read like a marker, and next to an
--- escaped quote and an escaped backslash.
---@type { text: string, trimmed_places: integer, ellipses_in_strings: integer }[]
local records_with_ellipses_in_strings = {
  { text = '["a…b","…",3,4]', trimmed_places = 1, ellipses_in_strings = 2 },
  { text = '{"t":"…","z":[1,2,3,4,5]}', trimmed_places = 1, ellipses_in_strings = 1 },
  { text = '"012345678…abc"', trimmed_places = 1, ellipses_in_strings = 1 },
  { text = '"0123456789ab…"', trimmed_places = 1, ellipses_in_strings = 0 },
  { text = '{"0123…456789abc":"x…0123456789…"}', trimmed_places = 2, ellipses_in_strings = 2 },
  { text = '[1,2,3,"…","… 2 more items",["…"]]', trimmed_places = 1, ellipses_in_strings = 0 },
  { text = '["… 2 more items","… 1 more character",3,4]', trimmed_places = 3, ellipses_in_strings = 2 },
  { text = '{"… 1 more item":"… 6 more characters"}', trimmed_places = 2, ellipses_in_strings = 2 },
  { text = '["\\"…\\"","01234567\\\\…abc",3,4]', trimmed_places = 2, ellipses_in_strings = 1 },
}

--- Point 18's varied records, the records cut in several places and the
--- records whose strings hold `…`.
---@type string[]
local varied_records_with_ellipses = vim.list_extend({}, varied_records)
vim.list_extend(varied_records_with_ellipses, texts_of(records_cut_in_several_places))
vim.list_extend(varied_records_with_ellipses, texts_of(records_with_ellipses_in_strings))

test('with the small limits, ["a…b","…",3,4] keeps both `…` inside their strings and its marker line reads `… 1 more item`', function()
  assert_formats_with_small_limits('["a…b","…",3,4]', { "[", '  "a…b",', '  "…",', "  3,", "  … 1 more item", "]" })
end)

test("a `…` a record's string holds stays inside a string when it is shown, and is not in the lines when it is cut off or among the hidden items", function()
  for _, record in ipairs(records_with_ellipses_in_strings) do
    local label = vim.inspect(record.text) .. " with small limits"
    assert_record_decodes(record.text)
    local lines, trimmed_places = json_formatter.format(record.text, SMALL_LIMITS)
    assert_eq(trimmed_places, record.trimmed_places, label .. ", trimmed places:")
    local ellipses_in_strings = 0
    for _, line in ipairs(lines) do
      local _, ellipses = line:gsub("…", "")
      ellipses_in_strings = ellipses_in_strings + ellipses - #ellipses_outside_strings(line)
    end
    assert_eq(ellipses_in_strings, record.ellipses_in_strings, label .. ", `…` inside strings:")
  end
end)

test("with the small limits, the `…` outside strings in a varied set's lines are as many as the trimmed places, and each begins a marker: `…`, one space and a digit", function()
  local all_trimmed_places = 0
  for _, text in ipairs(varied_records_with_ellipses) do
    local label = vim.inspect(text) .. " with small limits"
    local lines, trimmed_places = json_formatter.format(text, SMALL_LIMITS)
    local ellipses = 0
    for position, line in ipairs(lines) do
      for _, at in ipairs(ellipses_outside_strings(line)) do
        ellipses = ellipses + 1
        assert_match(line:sub(at), "^… %d", ("%s, line %d, a `…` outside a string:"):format(label, position))
      end
    end
    assert_eq(ellipses, trimmed_places, label .. ", `…` outside strings against the trimmed places:")
    all_trimmed_places = all_trimmed_places + trimmed_places
  end
  assert_eq(all_trimmed_places > 0, true, "the varied set has trimmed places with small limits:")
end)

test("without limits, no line of the varied set has a `…` outside a string", function()
  for _, text in ipairs(varied_records_with_ellipses) do
    for position, line in ipairs((json_formatter.format(text))) do
      assert_deep_eq(ellipses_outside_strings(line), {}, ("%s without limits, line %d, positions of `…` outside strings:"):format(vim.inspect(text), position))
    end
  end
end)

test("an array's marker line begins, after its indentation, with `…`, and a line that begins with `…` is an array's marker line", function()
  local array_marker_lines = 0
  for _, text in ipairs(varied_records_with_ellipses) do
    for position, line in ipairs((json_formatter.format(text, SMALL_LIMITS))) do
      local label = ("%s with small limits, line %d"):format(vim.inspect(text), position)
      for _, at in ipairs(ellipses_outside_strings(line)) do
        if line:find("^… [%d,]+ more items?$", at) then
          array_marker_lines = array_marker_lines + 1
          assert_match(line:sub(1, at - 1), "^ *$", label .. ", what comes before an array's marker:")
        end
      end
      if line:find("^ *…") then
        assert_match(line, "^ *… [%d,]+ more items?$", label .. ", a line beginning with `…`:")
      end
    end
  end
  assert_eq(array_marker_lines > 0, true, "the varied set has array marker lines with small limits:")
end)

test("the lines of a trimmed record, joined with line feeds, are rejected by the built-in JSON decoder", function()
  local trimmed_records = 0
  for _, text in ipairs(varied_records_with_ellipses) do
    local lines, trimmed_places = json_formatter.format(text, SMALL_LIMITS)
    if trimmed_places > 0 then
      trimmed_records = trimmed_records + 1
      local lines_decode = pcall(vim.json.decode, table.concat(lines, "\n"))
      assert_eq(lines_decode, false, vim.inspect(text) .. " with small limits, its lines decode:")
    end
  end
  assert_eq(trimmed_records >= #records_with_ellipses_in_strings, true, "the varied set has trimmed records with small limits:")
end)

--- The records with nothing long of point 39, of every shape it lists.
---@type string[]
local records_with_nothing_long = {
  '{"a":[{"b":{"c":[[{"d":{"e":[1,{"f":"deep"}]}}]]}}]}',
  '{"a":{},"b":[],"c":[{},[],{"d":{}}],"e":{"f":{"g":[[]]}}}',
  '{"a":1,"b":2,"c":3,"d":4,"e":5}',
  '{"o":{"a":1,"b":2,"c":3,"d":4},"z":[{"c":3,"d":4}]}',
  '[{"a":1,"b":2,"c":3,"d":4},2,3]',
  '["say \\"hi\\"","a\\\\b","\\u00e9\\n\\t"]',
  '{"\\"k\\"":"\\b\\f\\r\\/"}',
  '{"é ü ñ":"✓ 漢字 😀","emoji":["😀","é"]}',
  '{"integers":[0,-7,12345678901234567890],"decimals":[18.40,-0.5,3.14],"exponents":[1.2e-3,1E+2,-6.02E23],"minus zero":-0}',
  '{"yes":true,"no":false,"nothing":null,"words":[true,false,null]}',
  '[1,"two",[]]',
  '"1.0"',
  "-1.5e10",
  "true",
  "false",
  "null",
  "[]",
  "{}",
  compact_record,
  unevenly_spaced_record,
}

test("a record with nothing long, of every shape, gives with the small limits exactly the lines it gives without limits, and no trimmed places", function()
  for _, text in ipairs(records_with_nothing_long) do
    assert_record_decodes(text)
    assert_small_limits_change_nothing(text)
    assert_reports_trimmed_places(text, SMALL_LIMITS, 0)
  end
end)

test("a record with an array of exactly the items limit or a string of exactly the characters limit gives with the small limits exactly the lines it gives without limits, and no trimmed places", function()
  ---@type string[]
  local texts = { "[1,2,3]", '"0123456789"', '{"a":[1,2,3],"s":"0123456789"}' }
  vim.list_extend(texts, texts_of(records_with_arrays_of_exactly_the_limit))
  vim.list_extend(texts, texts_of(records_with_strings_of_exactly_the_limit))
  for _, text in ipairs(texts) do
    assert_small_limits_change_nothing(text)
    assert_reports_trimmed_places(text, SMALL_LIMITS, 0)
  end
end)

--- Limits far larger than anything in point 18's varied set: no record of
--- it has as many bytes, so none has an array of as many items or a string
--- of as many characters.
---@type JsonTrimLimits
local LIMITS_FAR_LARGER_THAN_THE_VARIED_SET = { array_items = 1000000, string_characters = 1000000 }

test("with limits far larger than anything in it, every record of point 18's varied set formats to the same lines as without limits", function()
  for _, text in ipairs(varied_records) do
    local label = vim.inspect(text) .. " with limits far larger than it"
    assert_eq(#text < LIMITS_FAR_LARGER_THAN_THE_VARIED_SET.array_items, true, label .. ", fewer bytes than the items limit:")
    assert_eq(#text < LIMITS_FAR_LARGER_THAN_THE_VARIED_SET.string_characters, true, label .. ", fewer bytes than the characters limit:")
    local lines, trimmed_places = json_formatter.format(text, LIMITS_FAR_LARGER_THAN_THE_VARIED_SET)
    assert_deep_eq(lines, (json_formatter.format(text)), label .. ", lines against those without limits:")
    assert_eq(trimmed_places, 0, label .. ", trimmed places:")
  end
end)

--- How many items the long array of point 40 has, and how many characters
--- its long string has: far more than either limit, small or default.
local ITEMS_OF_THE_LONG_ARRAY = 10000
local CHARACTERS_OF_THE_LONG_STRING = 50000

--- An array that is the whole record, of the numbers 1 to `count` as
--- written.
---@param count integer how many items the array has
---@return string
local function array_of_items(count)
  ---@type string[]
  local items = {}
  for item = 1, count do
    items[item] = tostring(item)
  end
  return "[" .. table.concat(items, ",") .. "]"
end

--- The long array of point 40, the whole record.
local long_array_record = array_of_items(ITEMS_OF_THE_LONG_ARRAY)

--- The long string of point 40, the whole record: 50,000 single-byte
--- characters.
local long_string_record = '"' .. ("x"):rep(CHARACTERS_OF_THE_LONG_STRING) .. '"'

--- A record whose members' values are an array of one item more than the
--- default items limit and a string of one character more than the default
--- characters limit.
local record_longer_than_the_default_limits = '{"items":'
  .. array_of_items(json_formatter.DEFAULT_LIMITS.array_items + 1)
  .. ',"text":"'
  .. ("y"):rep(json_formatter.DEFAULT_LIMITS.string_characters + 1)
  .. '"}'

--- How many bytes of the first line that differs a failure of
--- `assert_same_lines` shows of each version at most (a few more to end on
--- a whole character), and how many of them come before the first byte
--- that differs.
local BYTES_SHOWN_OF_A_DIFFERING_LINE = 60
local BYTES_SHOWN_BEFORE_THE_DIFFERENCE = 20

--- `line`'s bytes `from` to `to`, carried on past `to` to the end of the
--- UTF-8 character there, so a failure never shows half of a `…`.
---@param line string? a line, or nil past the end of its list
---@param from integer the first byte shown, the start of a character
---@param to integer the last byte shown, before carrying on
---@return string?
local function piece_of_line(line, from, to)
  if line == nil then
    return nil
  end
  while line:find("^[\128-\191]", to + 1) do
    to = to + 1
  end
  return line:sub(from, to)
end

--- Asserts that `lines` are exactly the lines `expected`, every line
--- compared, for a record too long to print: a failure names `record_name`
--- and shows only how many lines each list has, the position of the first
--- line that differs, and a piece of at most about 60 bytes of each version
--- of it, around the first byte that differs.
---@param lines string[] the lines the formatter returned
---@param expected string[] the lines it must return
---@param record_name string names the record, and how it was formatted, in a failure
local function assert_same_lines(lines, expected, record_name)
  local position = 1
  while lines[position] ~= nil and lines[position] == expected[position] do
    position = position + 1
  end
  local line, expected_line = lines[position], expected[position]
  local first_byte = 1
  if line ~= nil and expected_line ~= nil then
    while line:byte(first_byte) == expected_line:byte(first_byte) do
      first_byte = first_byte + 1
    end
  end
  local from = math.max(1, first_byte - BYTES_SHOWN_BEFORE_THE_DIFFERENCE)
  -- Start on a whole character. The bytes before the first that differs
  -- are the same in both versions, and moving back only shows more.
  local either_line = line or expected_line or ""
  while from > 1 and either_line:find("^[\128-\191]", from) do
    from = from - 1
  end
  local to = from + BYTES_SHOWN_OF_A_DIFFERING_LINE - 1
  assert_eq(
    piece_of_line(line, from, to),
    piece_of_line(expected_line, from, to),
    ("%s: lines returned %d, expected %d; the first line that differs is line %d, shown from byte %d:"):format(record_name, #lines, #expected, position, from)
  )
end

test("an array of 10,000 items formatted without limits gives 10,002 lines, none of them a marker, and no trimmed places", function()
  local label = "the array of 10,000 items without limits"
  local lines, trimmed_places = json_formatter.format(long_array_record)
  assert_deep_eq(positions_of_lines_holding(lines, "…"), {}, label .. ", lines holding a marker:")
  ---@type string[]
  local expected = { "[" }
  for item = 1, ITEMS_OF_THE_LONG_ARRAY do
    expected[#expected + 1] = "  " .. item .. (item < ITEMS_OF_THE_LONG_ARRAY and "," or "")
  end
  expected[#expected + 1] = "]"
  assert_same_lines(lines, expected, label)
  assert_eq(trimmed_places, 0, label .. ", trimmed places:")
end)

test("a string of 50,000 characters formatted without limits gives one line holding all of it, and no trimmed places", function()
  local label = "the string of 50,000 characters without limits"
  local lines, trimmed_places = json_formatter.format(long_string_record)
  assert_same_lines(lines, { long_string_record }, label)
  assert_eq(trimmed_places, 0, label .. ", trimmed places:")
end)

test("a record with an array longer than the default items limit and a string longer than the default characters limit, formatted without limits, decodes to the same value as the record", function()
  assert_lines_decode_to_the_record(record_longer_than_the_default_limits, "the record longer than the default limits, without limits,")
end)

test("passing no limits and passing nil give the same lines and the same trimmed places", function()
  ---@type { name?: string, text: string }[]
  local records = {
    { name = "the array of 10,000 items", text = long_array_record },
    { name = "the string of 50,000 characters", text = long_string_record },
    { name = "the record longer than the default limits", text = record_longer_than_the_default_limits },
    { text = "[1,2,3,4,5]" },
    { text = '"0123456789abcdef"' },
    { text = '{"0123456789abcdef":[1,2,3,4,5]}' },
    { name = 'the blank record ""', text = "" },
  }
  for _, record in ipairs(records) do
    local label = (record.name or vim.inspect(record.text)) .. " with no limits and with nil"
    local lines, trimmed_places = json_formatter.format(record.text)
    local nil_lines, nil_trimmed_places = json_formatter.format(record.text, nil)
    assert_same_lines(nil_lines, lines, label)
    assert_eq(nil_trimmed_places, trimmed_places, label .. ", trimmed places:")
  end
end)

--- The PRD's own figures for the default limits, each the whole record:
--- an array of the numbers 1 to 9,999, and a string of 39,907 single-byte
--- characters.
local array_of_9999_items = array_of_items(9999)
local string_of_39907_characters = '"' .. ("x"):rep(39907) .. '"'

test("the default limits are one value of 20 items per array and 2,000 characters per string, which passed as it is cuts an array of 9,999 items after 20 with 9,979 left out and a string of 39,907 characters after 2,000 with 37,907 left out", function()
  assert_deep_eq(json_formatter.DEFAULT_LIMITS, { array_items = 20, string_characters = 2000 }, "the default limits:")

  local array_label = "the array of 9,999 items with the default limits"
  local array_lines, array_trimmed_places = json_formatter.format(array_of_9999_items, json_formatter.DEFAULT_LIMITS)
  ---@type string[]
  local expected = { "[" }
  for item = 1, 20 do
    expected[#expected + 1] = "  " .. item .. ","
  end
  expected[#expected + 1] = "  … 9,979 more items"
  expected[#expected + 1] = "]"
  assert_same_lines(array_lines, expected, array_label)
  assert_eq(array_trimmed_places, 1, array_label .. ", trimmed places:")

  local string_label = "the string of 39,907 characters with the default limits"
  local string_lines, string_trimmed_places = json_formatter.format(string_of_39907_characters, json_formatter.DEFAULT_LIMITS)
  assert_same_lines(string_lines, { '"' .. ("x"):rep(2000) .. '"  … 37,907 more characters' }, string_label)
  assert_eq(string_trimmed_places, 1, string_label .. ", trimmed places:")
end)

test("with the default limits, an array of exactly the default items and a string of exactly the default characters come out as they do without limits, and no trimmed places", function()
  local limits = json_formatter.DEFAULT_LIMITS
  ---@type { name: string, text: string }[]
  local records = {
    { name = "the array of exactly the default items", text = array_of_items(limits.array_items) },
    { name = "the string of exactly the default characters", text = '"' .. ("x"):rep(limits.string_characters) .. '"' },
  }
  for _, record in ipairs(records) do
    local label = record.name .. " with the default limits"
    local lines, trimmed_places = json_formatter.format(record.text, limits)
    assert_same_lines(lines, (json_formatter.format(record.text)), label)
    assert_eq(trimmed_places, 0, label .. ", trimmed places:")
  end
end)

test("formatting with the default limits leaves them holding the same two numbers", function()
  assert_deep_eq(json_formatter.DEFAULT_LIMITS, default_limits_as_loaded, "the default limits after the cases before this one formatted with them:")
  ---@type { name: string, text: string }[]
  local records = {
    { name = "the array of 9,999 items", text = array_of_9999_items },
    { name = "the string of 39,907 characters", text = string_of_39907_characters },
    { name = "a record with nothing long", text = compact_record },
    { name = 'the blank record ""', text = "" },
  }
  for _, record in ipairs(records) do
    json_formatter.format(record.text, json_formatter.DEFAULT_LIMITS)
    assert_deep_eq(json_formatter.DEFAULT_LIMITS, default_limits_as_loaded, "the default limits after formatting " .. record.name .. " with them:")
  end
end)

--- Every text of point 17, none of which is valid JSON.
---@type string[]
local texts_of_point_17 = vim.list_extend({}, texts_that_are_not_json)
vim.list_extend(texts_of_point_17, texts_with_a_raw_line_break_inside_a_string)
vim.list_extend(texts_of_point_17, texts_with_a_raw_line_break_between_words)
vim.list_extend(texts_of_point_17, texts_closing_what_is_not_open)

test("every text of point 17 that is not valid JSON, formatted with the small limits, returns a list of lines and a number of trimmed places without raising or looping", function()
  for _, text in ipairs(texts_of_point_17) do
    assert_formats_to_lines_without_line_breaks(text, SMALL_LIMITS)
  end
end)

--- The texts of point 42 beyond point 17's, that break inside the paths
--- trimming adds, one list for each case of point 42 after its first, which
--- formats point 17's texts: arrays longer than the limit, strings longer
--- than the limit with the bytes each is written with, and raw line breaks
--- in hidden items and cut strings. Point 69 classifies every line the
--- formatter returns for each.
---@type { arrays: string[], strings: { text: string, bytes: integer }[], line_breaks: string[] }
local texts_of_point_42 = {
  arrays = { "[1,2,3,4,5", "[1,2,3,", "[1,2,3,]", '[1,2,3,{"a":1],5]' },
  -- Bytes that are not UTF-8 are written as Lua's decimal escapes, each
  -- followed by something that is not a digit.
  strings = {
    { text = '"0123456789abcdef', bytes = 17 },
    { text = '"012345678\\', bytes = 11 },
    { text = '"0123456789\\', bytes = 12 },
    { text = '"012345678\\u00', bytes = 14 },
    { text = '"012345678\\u0"', bytes = 14 },
    { text = '{"t":"012345678\\u0","z":1}', bytes = 26 },
    { text = '"012345678\255abc"', bytes = 15 },
    { text = '"012345678\195"', bytes = 12 },
    { text = '"012345678\240\159abc"', bytes = 16 },
    { text = '"012345678\128abc"', bytes = 15 },
    { text = '"0123456789\128\128\128"', bytes = 15 },
  },
  line_breaks = {
    '[1,2,3,"a\nb",5]',
    '[1,2,3,"a\r\nb",5]',
    "[1,2,3,4,\n5]",
    "[1,2,3,4\r\n,5]",
    '"01234\n56789abcdef"',
    '"01234\r\n56789abcdef"',
    '"01234\r56789abcdef"',
    '"0123456789ab\ncdef"',
    '"0123456789ab\r\ncdef"',
  },
}

test("an array longer than the limit that never closes, ends in a comma, has a comma before its bracket or a closer of the wrong kind among its hidden items does not raise with the small limits", function()
  for _, text in ipairs(texts_of_point_42.arrays) do
    assert_formats_to_lines_without_line_breaks(text, SMALL_LIMITS)
  end
end)

test("a string longer than the limit that never closes, whose cut meets a backslash or a \\u escape cut off by the end of the text, with a \\u escape of too few digits or with bytes that are not UTF-8 at the cut does not raise with the small limits", function()
  for _, written in ipairs(texts_of_point_42.strings) do
    assert_bytes_as_written(written.text, written.bytes)
    assert_formats_to_lines_without_line_breaks(written.text, SMALL_LIMITS)
  end
end)

test("a raw line break inside a hidden item, between hidden items, or in the shown or the hidden part of a cut string gives with the small limits no line holding a line break", function()
  for _, text in ipairs(texts_of_point_42.line_breaks) do
    assert_formats_to_lines_without_line_breaks(text, SMALL_LIMITS)
  end
end)

test("the formatter loaded by path in a worker thread trims a record longer than the default limits it holds there to the lines and trimmed places the same call gives on the main thread, handed back as a list of strings and a number", function()
  local label = "the record longer than the default limits, formatted with them in a worker thread"
  local expected_lines, expected_trimmed_places = json_formatter.format(record_longer_than_the_default_limits, json_formatter.DEFAULT_LIMITS)
  assert_eq(expected_trimmed_places, 2, "on the main thread, the trimmed places of the record longer than the default limits:")
  local lines, trimmed_places = result_from_worker_thread(record_longer_than_the_default_limits, true)
  assert_eq(type(trimmed_places), "number", label .. ", the type of the trimmed places:")
  assert_same_lines(lines, expected_lines, label)
  assert_eq(trimmed_places, expected_trimmed_places, label .. ", trimmed places:")
end)

test("the formatter loaded by path where the editor's global is absent trims a record longer than the default limits it holds to the lines and trimmed places it gives with the editor's global", function()
  local label = "the record longer than the default limits, formatted with them without the editor's global"
  local environment = copy_of_globals()
  environment.vim = nil
  ---@module "andrew.jsonl.json_formatter"
  local formatter = setfenv(assert(loadfile(json_formatter_path)), environment)()
  local lines, trimmed_places = formatter.format(record_longer_than_the_default_limits, formatter.DEFAULT_LIMITS)
  local expected_lines, expected_trimmed_places = json_formatter.format(record_longer_than_the_default_limits, json_formatter.DEFAULT_LIMITS)
  assert_same_lines(lines, expected_lines, label)
  assert_eq(trimmed_places, expected_trimmed_places, label .. ", trimmed places:")
end)

--- Returns the spans of `line`, a line the formatter returns or a line of
--- point 70, in the order they occur on the line, having checked that they
--- are a list and that the kind of each is one the formatter lists (point
--- 66); a failure names the line.
---@param line string a line as the formatter returns it, or a line of point 70
---@return JsonSpan[] spans
local function spans_of_listed_kinds(line)
  local spans = json_formatter.spans(line)
  assert_eq(vim.islist(spans), true, vim.inspect(line) .. ", its spans are a list: " .. vim.inspect(spans))
  assert_eq(vim.islist(json_formatter.TOKEN_KINDS), true, vim.inspect(line) .. ", the formatter's kinds to check its spans against are a list: " .. vim.inspect(json_formatter.TOKEN_KINDS))
  for position, span in ipairs(spans) do
    assert_eq(vim.list_contains(json_formatter.TOKEN_KINDS, span.kind), true, ("%s, span %d, its kind %s is one the formatter lists:"):format(vim.inspect(line), position, vim.inspect(span.kind)))
  end
  return spans
end

--- Asserts that `line`, a line the formatter returns or a line of point 70,
--- classifies to exactly the spans `expected`, in the order they occur on
--- the line; a failure names the line. Classification is given the line and
--- nothing else.
---@param line string a line as the formatter returns it, or a line of point 70
---@param expected JsonSpan[] the spans classification must return, in order
local function assert_spans(line, expected)
  assert_deep_eq(spans_of_listed_kinds(line), expected, vim.inspect(line) .. ", spans:")
end

--- Asserts that the spans of `line`, a line the formatter returns, hold
--- exactly the texts `span_texts`, in order, and leave exactly the texts
--- `texts_outside_spans` before, between and after them; a failure names the
--- line.
---@param line string a line as the formatter returns it
---@param span_texts string[] the text each span must hold, in order
---@param texts_outside_spans string[] the text before the first span, between each two and after the last
local function assert_texts_in_and_outside_spans(line, span_texts, texts_outside_spans)
  ---@type string[]
  local actual_span_texts = {}
  ---@type string[]
  local actual_texts_outside_spans = {}
  local next_column = 0
  for _, span in ipairs(spans_of_listed_kinds(line)) do
    actual_span_texts[#actual_span_texts + 1] = line:sub(span.start_column + 1, span.end_column)
    actual_texts_outside_spans[#actual_texts_outside_spans + 1] = line:sub(next_column + 1, span.start_column)
    next_column = span.end_column
  end
  actual_texts_outside_spans[#actual_texts_outside_spans + 1] = line:sub(next_column + 1)
  assert_deep_eq(actual_span_texts, span_texts, vim.inspect(line) .. ", the text of each span:")
  assert_deep_eq(actual_texts_outside_spans, texts_outside_spans, vim.inspect(line) .. ", the text before, between and after the spans:")
end

--- Returns the spans of `line`, a line the formatter returns, whose kind
--- is `kind`, in the order they occur on the line (points 54, 56, 58, 60,
--- 61, 62, 63, 65, 66, 73 and 75).
---@param line string a line as the formatter returns it
---@param kind JsonTokenKind the kind of the spans to keep
---@return JsonSpan[] spans_of_the_kind
local function spans_of_kind(line, kind)
  ---@type JsonSpan[]
  local spans_of_the_kind = {}
  for _, span in ipairs(spans_of_listed_kinds(line)) do
    if span.kind == kind then
      spans_of_the_kind[#spans_of_the_kind + 1] = span
    end
  end
  return spans_of_the_kind
end

--- The spans of `  "name": "ada"` and of the same line with its comma
--- (point 44).
---@type JsonSpan[]
local SPANS_OF_NAME_ADA = {
  { start_column = 2, end_column = 8, kind = "key" },
  { start_column = 10, end_column = 15, kind = "string" },
}

test('a member line with a string value, `  "name": "ada"`, has exactly two spans, key 2–8 then string 10–15, each a start column, an end column and a kind and nothing else', function()
  assert_spans('  "name": "ada"', SPANS_OF_NAME_ADA)
end)

test("a member line with a string value that ends in the line's comma has the same two spans: the comma is in neither", function()
  assert_spans('  "name": "ada",', SPANS_OF_NAME_ADA)
end)

test("the spans of a member line with a string value hold the key's and the string's quotes, and the indentation, the colon, the space after it and the line's comma are in no span", function()
  assert_texts_in_and_outside_spans('  "name": "ada",', { '"name"', '"ada"' }, { "  ", ": ", "," })
end)

--- The spans of `  "n": 42` and of the same line with its comma (point 45).
---@type JsonSpan[]
local SPANS_OF_N_42 = {
  { start_column = 2, end_column = 5, kind = "key" },
  { start_column = 7, end_column = 9, kind = "number" },
}

--- The one span of `  7`, a number that is an item of an array, and of the
--- same line with its comma (point 45).
---@type JsonSpan[]
local SPANS_OF_ITEM_7 = {
  { start_column = 2, end_column = 3, kind = "number" },
}

test('a member line with a number value, `  "n": 42`, has exactly two spans, key 2–5 then number 7–9', function()
  assert_spans('  "n": 42', SPANS_OF_N_42)
end)

test("a member line with a number value that ends in the line's comma has the same two spans: the comma is in neither", function()
  assert_spans('  "n": 42,', SPANS_OF_N_42)
end)

test("an item of an array that is a number, `  7`, has exactly one span, number 2–3", function()
  assert_spans("  7", SPANS_OF_ITEM_7)
end)

test("an item of an array that is a number, on a line that ends in the line's comma, `  7,`, has the same one span: the comma is in no span", function()
  assert_spans("  7,", SPANS_OF_ITEM_7)
end)

test("a number that is the whole record, `42`, has exactly one span, number 0–2", function()
  assert_spans("42", { { start_column = 0, end_column = 2, kind = "number" } })
end)

test('a member line with the value true and a comma, `  "b": true,`, has exactly two spans, key 2–5 then literal 7–11: the comma is in neither', function()
  assert_spans('  "b": true,', {
    { start_column = 2, end_column = 5, kind = "key" },
    { start_column = 7, end_column = 11, kind = "literal" },
  })
end)

test('a member line with the value false, `  "b": false`, has exactly two spans, key 2–5 then literal 7–12', function()
  assert_spans('  "b": false', {
    { start_column = 2, end_column = 5, kind = "key" },
    { start_column = 7, end_column = 12, kind = "literal" },
  })
end)

test('a member line with the value null, `  "b": null`, has exactly two spans, key 2–5 then literal 7–11', function()
  assert_spans('  "b": null', {
    { start_column = 2, end_column = 5, kind = "key" },
    { start_column = 7, end_column = 11, kind = "literal" },
  })
end)

test("an item of an array that is true, `  true`, has exactly one span, literal 2–6", function()
  assert_spans("  true", { { start_column = 2, end_column = 6, kind = "literal" } })
end)

test("an item of an array that is null, on a line that ends in the line's comma, `  null,`, has exactly one span, literal 2–6: the comma is in no span", function()
  assert_spans("  null,", { { start_column = 2, end_column = 6, kind = "literal" } })
end)

test("null as the whole record, `null`, has exactly one span, literal 0–4", function()
  assert_spans("null", { { start_column = 0, end_column = 4, kind = "literal" } })
end)

test("false as the whole record, `false`, has exactly one span, literal 0–5", function()
  assert_spans("false", { { start_column = 0, end_column = 5, kind = "literal" } })
end)

--- The one span of `  "item"`, a string that is an item of an array, and of
--- the same line with its comma (point 47).
---@type JsonSpan[]
local SPANS_OF_STRING_ITEM = {
  { start_column = 2, end_column = 8, kind = "string" },
}

test("an item of an array that is a string, on a line that ends in the line's comma, `  \"item\",`, has exactly one span, string 2–8, and no key span: the quotes are in the span and the comma is not", function()
  assert_spans('  "item",', SPANS_OF_STRING_ITEM)
end)

test('an item of an array that is a string, `  "item"`, has the same one span, string 2–8, and no key span', function()
  assert_spans('  "item"', SPANS_OF_STRING_ITEM)
end)

test('a string that is the whole record, `"whole"`, has exactly one span, string 0–7, holding its quotes, and no key span', function()
  assert_spans('"whole"', { { start_column = 0, end_column = 7, kind = "string" } })
end)

test("a line holding only an opening or closing bracket or brace, `{`, `[`, `}` or `]`, has no spans: the result is a list with no elements, not nil", function()
  for _, line in ipairs({ "{", "[", "}", "]" }) do
    assert_spans(line, {})
  end
end)

test("a closing brace or bracket that ends in the line's comma, `},` or `],`, has no spans", function()
  for _, line in ipairs({ "},", "]," }) do
    assert_spans(line, {})
  end
end)

test("an empty object or array, `{}` or `[]`, has no spans, with the line's comma or without", function()
  for _, line in ipairs({ "{}", "[]", "{},", "[]," }) do
    assert_spans(line, {})
  end
end)

test("a line holding only brackets or braces has no spans at any indentation: `    }`, `  ],`, `  {` and `    [],`", function()
  for _, line in ipairs({ "    }", "  ],", "  {", "    []," }) do
    assert_spans(line, {})
  end
end)

--- The one span of a member line whose value opens an object or array, or
--- is an empty one, with key `"a"` indented two spaces: `  "a": {`,
--- `  "a": [`, `  "a": {}`, `  "a": []` and the last two with the line's
--- comma (point 49).
---@type JsonSpan[]
local SPANS_OF_KEY_A_BEFORE_AN_OBJECT_OR_ARRAY = {
  { start_column = 2, end_column = 5, kind = "key" },
}

test('a member line that opens an object or array, `  "a": {` or `  "a": [`, has exactly one span, key 2–5: the opening brace or bracket is in no span', function()
  for _, line in ipairs({ '  "a": {', '  "a": [' }) do
    assert_spans(line, SPANS_OF_KEY_A_BEFORE_AN_OBJECT_OR_ARRAY)
  end
end)

test('a member line whose value is an empty object or array, `  "a": {}` or `  "a": []`, has exactly one span, key 2–5: the braces and brackets are in no span', function()
  for _, line in ipairs({ '  "a": {}', '  "a": []' }) do
    assert_spans(line, SPANS_OF_KEY_A_BEFORE_AN_OBJECT_OR_ARRAY)
  end
end)

test("a member line whose value is an empty object or array that ends in the line's comma, `  \"a\": {},` or `  \"a\": [],`, has the same one span, key 2–5: the braces, brackets and comma are in no span", function()
  for _, line in ipairs({ '  "a": {},', '  "a": [],' }) do
    assert_spans(line, SPANS_OF_KEY_A_BEFORE_AN_OBJECT_OR_ARRAY)
  end
end)

--- Lines holding nothing but spaces: one, two and four (point 50).
---@type string[]
local lines_of_only_spaces = { " ", "  ", "    " }
--- Lines holding a tab: a tab alone, two tabs, a space before a tab, a tab
--- before two spaces, a tab between spaces, and spaces and tabs in turn
--- (point 50).
---@type string[]
local lines_holding_a_tab = { "\t", "\t\t", " \t", "\t  ", "  \t  ", " \t \t " }
--- Every blank line: the empty line, the lines of only spaces and the lines
--- holding a tab (point 50).
---@type string[]
local blank_lines = vim.list_extend(vim.list_extend({ "" }, lines_of_only_spaces), lines_holding_a_tab)

test("the empty line has no spans: the result is a list with no elements, not nil", function()
  assert_spans("", {})
end)

test("a line of only spaces, one, two or four of them, has no spans", function()
  for _, line in ipairs(lines_of_only_spaces) do
    assert_spans(line, {})
  end
end)

test("a line holding a tab, or spaces and tabs, has no spans: a tab alone, two tabs, a space before a tab, a tab before spaces, a tab between spaces, and spaces and tabs in turn", function()
  for _, line in ipairs(lines_holding_a_tab) do
    assert_spans(line, {})
  end
end)

test("classifying a blank line, empty or of only spaces and tabs, does not raise", function()
  for _, line in ipairs(blank_lines) do
    local has_returned, error_value = pcall(json_formatter.spans, line)
    assert_eq(has_returned, true, vim.inspect(line) .. " raised: " .. tostring(error_value))
  end
end)

--- The indentation of one level of nesting: two spaces (point 4).
local INDENTATION_OF_ONE_LEVEL = "  "
--- The deepest level at which point 51 writes point 44's member line.
local DEEPEST_LEVEL = 10

--- Returns point 44's member line, `"name": "ada"`, as the formatter writes
--- it `depth` levels deep, with the line's comma or without (point 51).
---@param depth integer the level of nesting, one for a member of the whole record
---@param has_comma boolean whether the line ends in the line's comma
---@return string line
local function name_ada_line_at_depth(depth, has_comma)
  return INDENTATION_OF_ONE_LEVEL:rep(depth) .. '"name": "ada"' .. (has_comma and "," or "")
end

--- Returns a copy of `spans` with every start and end column moved right by
--- `bytes`, each kind unchanged (point 51).
---@param spans JsonSpan[] the spans to move
---@param bytes integer how many bytes to move each column right by
---@return JsonSpan[] shifted_spans
local function spans_shifted_by(spans, bytes)
  ---@type JsonSpan[]
  local shifted_spans = {}
  for _, span in ipairs(spans) do
    shifted_spans[#shifted_spans + 1] = { start_column = span.start_column + bytes, end_column = span.end_column + bytes, kind = span.kind }
  end
  return shifted_spans
end

test('a member line two levels deep, `    "name": "ada",`, has exactly two spans, key 4–10 then string 12–17', function()
  assert_spans('    "name": "ada",', {
    { start_column = 4, end_column = 10, kind = "key" },
    { start_column = 12, end_column = 17, kind = "string" },
  })
end)

test('a member line five levels deep, `          "name": "ada",`, has exactly two spans, key 10–16 then string 18–23', function()
  assert_spans('          "name": "ada",', {
    { start_column = 10, end_column = 16, kind = "key" },
    { start_column = 18, end_column = 23, kind = "string" },
  })
end)

test("the member line `\"name\": \"ada\"` written at each depth from one to ten, with the line's comma or without, has the kinds of depth one, each start and end moved right by exactly the bytes of indentation added", function()
  for depth = 1, DEEPEST_LEVEL do
    for _, has_comma in ipairs({ false, true }) do
      local line = name_ada_line_at_depth(depth, has_comma)
      assert_spans(line, spans_shifted_by(SPANS_OF_NAME_ADA, #INDENTATION_OF_ONE_LEVEL * (depth - 1)))
    end
  end
end)

test("on the member line `\"name\": \"ada\"` at each depth from one to ten, with the line's comma or without, no span starts before the first byte that is not a space: the indentation is in no span", function()
  for depth = 1, DEEPEST_LEVEL do
    for _, has_comma in ipairs({ false, true }) do
      local line = name_ada_line_at_depth(depth, has_comma)
      local first_non_space_column = line:find("[^ ]") - 1
      for _, span in ipairs(spans_of_listed_kinds(line)) do
        assert_eq(span.start_column >= first_non_space_column, true, ("%s, the %s span starts at %d, before the first byte that is not a space, at %d:"):format(vim.inspect(line), span.kind, span.start_column, first_non_space_column))
      end
    end
  end
end)

test("an array's marker line two levels deep, `    … 2 more items`, has exactly one span, trimmed 4–20: it starts at the `…`, not at the indentation, and the count is no number span", function()
  assert_spans("    … 2 more items", { { start_column = 4, end_column = 20, kind = "trimmed" } })
end)

test("an array's marker line one level deep, `  … 2 more items`, has exactly one span, trimmed 2–18", function()
  assert_spans("  … 2 more items", { { start_column = 2, end_column = 18, kind = "trimmed" } })
end)

test("an array's marker line in the singular, `  … 1 more item`, has exactly one span, trimmed 2–17", function()
  assert_spans("  … 1 more item", { { start_column = 2, end_column = 17, kind = "trimmed" } })
end)

--- Array marker lines as the formatter writes them, none of them one the
--- first three cases of point 52 pin, each split into its indentation and
--- its marker: three levels deep, a count of two digits, and the singular
--- two levels deep (point 52).
---@type { indentation: string, marker: string }[]
local array_marker_lines = {
  { indentation = "      ", marker = "… 2 more items" },
  { indentation = "  ", marker = "… 12 more items" },
  { indentation = "    ", marker = "… 1 more item" },
}

test("the one span of an array's marker line three levels deep, with a count of two digits, or in the singular two levels deep, is trimmed, holds the whole marker, the `…`, the count and the words, and ends at the line's byte length: only the indentation is outside it", function()
  for _, marker_line in ipairs(array_marker_lines) do
    local line = marker_line.indentation .. marker_line.marker
    local spans = spans_of_listed_kinds(line)
    assert_eq(#spans, 1, vim.inspect(line) .. ", how many spans:")
    assert_eq(spans[1].kind, "trimmed", vim.inspect(line) .. ", the kind of the span:")
    assert_eq(spans[1].end_column, #line, vim.inspect(line) .. ", the end of the trimmed span against the line's byte length:")
    assert_eq(line:sub(spans[1].start_column + 1, spans[1].end_column), marker_line.marker, vim.inspect(line) .. ", the text of the trimmed span:")
    assert_eq(line:sub(1, spans[1].start_column), marker_line.indentation, vim.inspect(line) .. ", the text before the trimmed span:")
  end
end)

test('a member line whose string value was cut, `  "t": "0123456789",  … 3 more characters`, has exactly three spans, key 2–5, string 7–19 then trimmed 22–43: the comma and the two spaces before the marker are in no span', function()
  assert_spans('  "t": "0123456789",  … 3 more characters', {
    { start_column = 2, end_column = 5, kind = "key" },
    { start_column = 7, end_column = 19, kind = "string" },
    { start_column = 22, end_column = 43, kind = "trimmed" },
  })
end)

test('a member line whose string value was cut, without the line\'s comma, `  "t": "0123456789"  … 3 more characters`, has exactly three spans, key 2–5, string 7–19 then trimmed 21–42', function()
  assert_spans('  "t": "0123456789"  … 3 more characters', {
    { start_column = 2, end_column = 5, kind = "key" },
    { start_column = 7, end_column = 19, kind = "string" },
    { start_column = 21, end_column = 42, kind = "trimmed" },
  })
end)

test('a cut string that is an item of an array followed by a sibling, `  "0123456789",  … 3 more characters`, has exactly two spans, string 2–14 then trimmed 17–38: the line\'s comma is in neither', function()
  assert_spans('  "0123456789",  … 3 more characters', {
    { start_column = 2, end_column = 14, kind = "string" },
    { start_column = 17, end_column = 38, kind = "trimmed" },
  })
end)

test('a cut string that is the last item of an array, `  "0123456789"  … 3 more characters`, has exactly two spans, string 2–14 then trimmed 16–37', function()
  assert_spans('  "0123456789"  … 3 more characters', {
    { start_column = 2, end_column = 14, kind = "string" },
    { start_column = 16, end_column = 37, kind = "trimmed" },
  })
end)

test('a cut string that is the whole record, `"0123456789"  … 3 more characters`, has exactly two spans, string 0–12 then trimmed 14–35', function()
  assert_spans('"0123456789"  … 3 more characters', {
    { start_column = 0, end_column = 12, kind = "string" },
    { start_column = 14, end_column = 35, kind = "trimmed" },
  })
end)

--- The lines of point 53, a cut string and its marker as a member's value
--- with the line's comma and without, as an item of an array with the
--- line's comma and as its last item, and as the whole record; each with
--- the text its spans must hold, in order, and the text it must leave
--- before, between and after them.
---@type { line: string, span_texts: string[], texts_outside_spans: string[] }[]
local lines_of_a_cut_string_and_its_marker = {
  { line = '  "t": "0123456789",  … 3 more characters', span_texts = { '"t"', '"0123456789"', "… 3 more characters" }, texts_outside_spans = { "  ", ": ", ",  ", "" } },
  { line = '  "t": "0123456789"  … 3 more characters', span_texts = { '"t"', '"0123456789"', "… 3 more characters" }, texts_outside_spans = { "  ", ": ", "  ", "" } },
  { line = '  "0123456789",  … 3 more characters', span_texts = { '"0123456789"', "… 3 more characters" }, texts_outside_spans = { "  ", ",  ", "" } },
  { line = '  "0123456789"  … 3 more characters', span_texts = { '"0123456789"', "… 3 more characters" }, texts_outside_spans = { "  ", "  ", "" } },
  { line = '"0123456789"  … 3 more characters', span_texts = { '"0123456789"', "… 3 more characters" }, texts_outside_spans = { "", "  ", "" } },
}

test("on every line of a cut string and its marker, the string span ends at the string's closing quote, the trimmed span runs from the `…` to the end of the line, and the line's comma and the two spaces before the marker are in no span", function()
  for _, cut in ipairs(lines_of_a_cut_string_and_its_marker) do
    assert_texts_in_and_outside_spans(cut.line, cut.span_texts, cut.texts_outside_spans)
  end
end)

test('a member line whose key was cut and whose value is a number, `  "0123456789": 1,  … 6 more characters`, has exactly three spans, key 2–14, number 16–17 then trimmed 20–41: the cut key is still a key, and the line\'s comma and the two spaces before the marker are in no span', function()
  assert_spans('  "0123456789": 1,  … 6 more characters', {
    { start_column = 2, end_column = 14, kind = "key" },
    { start_column = 16, end_column = 17, kind = "number" },
    { start_column = 20, end_column = 41, kind = "trimmed" },
  })
end)

test('a member line whose key was cut and whose value is a number, without the line\'s comma, `  "0123456789": 1  … 6 more characters`, has exactly three spans, key 2–14, number 16–17 then trimmed 19–40: the number ends at its last digit, not at the marker', function()
  assert_spans('  "0123456789": 1  … 6 more characters', {
    { start_column = 2, end_column = 14, kind = "key" },
    { start_column = 16, end_column = 17, kind = "number" },
    { start_column = 19, end_column = 40, kind = "trimmed" },
  })
end)

test('a member line whose key was cut and whose value is null, `  "0123456789": null  … 6 more characters`, has exactly three spans, key 2–14, literal 16–20 then trimmed 22–43: the literal ends at its last letter, not at the marker', function()
  assert_spans('  "0123456789": null  … 6 more characters', {
    { start_column = 2, end_column = 14, kind = "key" },
    { start_column = 16, end_column = 20, kind = "literal" },
    { start_column = 22, end_column = 43, kind = "trimmed" },
  })
end)

test('a member line whose key was cut and whose value is a short string, `  "0123456789": "v",  … 6 more characters`, has exactly three spans, key 2–14, string 16–19 then trimmed 22–43: the marker is the key\'s, not the string\'s', function()
  assert_spans('  "0123456789": "v",  … 6 more characters', {
    { start_column = 2, end_column = 14, kind = "key" },
    { start_column = 16, end_column = 19, kind = "string" },
    { start_column = 22, end_column = 43, kind = "trimmed" },
  })
end)

--- The marker of the key `0123456789abcdef` cut to ten characters, which
--- ends each line of points 54 and 55 and is the first of the two markers
--- on each line of point 56.
local MARKER_OF_THE_CUT_KEY = "… 6 more characters"

--- The lines of point 54, a cut key with a value that is not cut: a
--- number with the line's comma and without, null, and a short string,
--- each ending in MARKER_OF_THE_CUT_KEY.
---@type string[]
local lines_of_a_cut_key_with_its_value = {
  '  "0123456789": 1,  … 6 more characters',
  '  "0123456789": 1  … 6 more characters',
  '  "0123456789": null  … 6 more characters',
  '  "0123456789": "v",  … 6 more characters',
}

test("each line of a cut key with a value that is not cut has exactly one trimmed span, which holds the key's whole marker and ends at the line's byte length", function()
  for _, line in ipairs(lines_of_a_cut_key_with_its_value) do
    local trimmed_spans = spans_of_kind(line, "trimmed")
    assert_eq(#trimmed_spans, 1, vim.inspect(line) .. ", how many trimmed spans:")
    assert_eq(trimmed_spans[1].end_column, #line, vim.inspect(line) .. ", the end of the trimmed span against the line's byte length:")
    assert_eq(line:sub(trimmed_spans[1].start_column + 1, trimmed_spans[1].end_column), MARKER_OF_THE_CUT_KEY, vim.inspect(line) .. ", the text of the trimmed span:")
  end
end)

test('a member line whose key was cut and whose value opens an array or object, `  "0123456789": [  … 6 more characters` or `  "0123456789": {  … 6 more characters`, has exactly two spans, key 2–14 then trimmed 19–40: the opening bracket or brace and the two spaces before the marker are in no span', function()
  for _, line in ipairs({ '  "0123456789": [  … 6 more characters', '  "0123456789": {  … 6 more characters' }) do
    assert_spans(line, {
      { start_column = 2, end_column = 14, kind = "key" },
      { start_column = 19, end_column = 40, kind = "trimmed" },
    })
  end
end)

test('a member line whose key was cut and whose value is an empty object or array that ends in the line\'s comma, `  "0123456789": {},  … 6 more characters` or `  "0123456789": [],  … 6 more characters`, has exactly two spans, key 2–14 then trimmed 21–42: the braces, brackets and comma are in no span', function()
  for _, line in ipairs({ '  "0123456789": {},  … 6 more characters', '  "0123456789": [],  … 6 more characters' }) do
    assert_spans(line, {
      { start_column = 2, end_column = 14, kind = "key" },
      { start_column = 21, end_column = 42, kind = "trimmed" },
    })
  end
end)

test('a member line whose key was cut and whose value is an empty array or object, without the line\'s comma, `  "0123456789": []  … 6 more characters` or `  "0123456789": {}  … 6 more characters`, has exactly two spans, key 2–14 then trimmed 20–41: the brackets and braces are in no span', function()
  for _, line in ipairs({ '  "0123456789": []  … 6 more characters', '  "0123456789": {}  … 6 more characters' }) do
    assert_spans(line, {
      { start_column = 2, end_column = 14, kind = "key" },
      { start_column = 20, end_column = 41, kind = "trimmed" },
    })
  end
end)

--- The lines of point 55, a cut key whose value opens an object or array
--- or is an empty one, with the line's comma and without, each with the
--- text it must leave before, between and after its two spans, the key
--- and MARKER_OF_THE_CUT_KEY.
---@type { line: string, texts_outside_spans: string[] }[]
local lines_of_a_cut_key_before_an_object_or_array = {
  { line = '  "0123456789": [  … 6 more characters', texts_outside_spans = { "  ", ": [  ", "" } },
  { line = '  "0123456789": {  … 6 more characters', texts_outside_spans = { "  ", ": {  ", "" } },
  { line = '  "0123456789": {},  … 6 more characters', texts_outside_spans = { "  ", ": {},  ", "" } },
  { line = '  "0123456789": [],  … 6 more characters', texts_outside_spans = { "  ", ": [],  ", "" } },
  { line = '  "0123456789": []  … 6 more characters', texts_outside_spans = { "  ", ": []  ", "" } },
  { line = '  "0123456789": {}  … 6 more characters', texts_outside_spans = { "  ", ": {}  ", "" } },
}

test("on every line of a cut key whose value opens an object or array, or is an empty one, the spans hold the key and the key's whole marker, and every bracket, brace and comma is outside them", function()
  for _, cut in ipairs(lines_of_a_cut_key_before_an_object_or_array) do
    assert_texts_in_and_outside_spans(cut.line, { '"0123456789"', MARKER_OF_THE_CUT_KEY }, cut.texts_outside_spans)
  end
end)

test('a member line whose key and string value were both cut, `  "0123456789": "0123456789",  … 6 more characters  … 3 more characters`, has exactly four spans, key 2–14, string 16–28, trimmed 31–52 then trimmed 54–75: each marker is a span of its own, the key\'s first', function()
  assert_spans('  "0123456789": "0123456789",  … 6 more characters  … 3 more characters', {
    { start_column = 2, end_column = 14, kind = "key" },
    { start_column = 16, end_column = 28, kind = "string" },
    { start_column = 31, end_column = 52, kind = "trimmed" },
    { start_column = 54, end_column = 75, kind = "trimmed" },
  })
end)

test('a member line whose key and string value were both cut, without the line\'s comma, `  "0123456789": "0123456789"  … 6 more characters  … 3 more characters`, has exactly four spans, key 2–14, string 16–28, trimmed 30–51 then trimmed 53–74', function()
  assert_spans('  "0123456789": "0123456789"  … 6 more characters  … 3 more characters', {
    { start_column = 2, end_column = 14, kind = "key" },
    { start_column = 16, end_column = 28, kind = "string" },
    { start_column = 30, end_column = 51, kind = "trimmed" },
    { start_column = 53, end_column = 74, kind = "trimmed" },
  })
end)

test("on a line with two markers, the first trimmed span ends where its marker's last word ends, the two spaces before the second marker are in no span, and the second trimmed span ends at the end of the line", function()
  ---@type { line: string, texts_outside_spans: string[] }[]
  local lines_with_two_markers = {
    { line = '  "0123456789": "0123456789",  … 6 more characters  … 3 more characters', texts_outside_spans = { "  ", ": ", ",  ", "  ", "" } },
    { line = '  "0123456789": "0123456789"  … 6 more characters  … 3 more characters', texts_outside_spans = { "  ", ": ", "  ", "  ", "" } },
  }
  for _, cut in ipairs(lines_with_two_markers) do
    assert_texts_in_and_outside_spans(cut.line, { '"0123456789"', '"0123456789"', MARKER_OF_THE_CUT_KEY, "… 3 more characters" }, cut.texts_outside_spans)
  end
end)

test('a record whose key and string value are both cut, `{"0123456789abcdef":"0123456789XYZ","b":2}`, formatted with the small limits, reports two trimmed places, and its lines hold two trimmed spans in all, one per trimmed place', function()
  local text = '{"0123456789abcdef":"0123456789XYZ","b":2}'
  local label = vim.inspect(text) .. " with small limits"
  local lines, trimmed_places = json_formatter.format(text, SMALL_LIMITS)
  assert_eq(trimmed_places, 2, label .. ", trimmed places:")
  local trimmed_spans = 0
  for _, line in ipairs(lines) do
    trimmed_spans = trimmed_spans + #spans_of_kind(line, "trimmed")
  end
  assert_eq(trimmed_spans, trimmed_places, label .. ", trimmed spans in its lines against the trimmed places:")
end)

test("an array's marker line two levels deep whose count has a thousands separator, `    … 9,979 more items`, has exactly one span, trimmed 4–24: the comma of the count is not the line's comma, and its digits are no number span", function()
  assert_spans("    … 9,979 more items", { { start_column = 4, end_column = 24, kind = "trimmed" } })
end)

test("an array's marker line whose count has two thousands separators, `  … 12,345,678 more items`, has exactly one span, trimmed 2–27: neither comma of the count ends it, and no group of its digits is a number span", function()
  assert_spans("  … 12,345,678 more items", { { start_column = 2, end_column = 27, kind = "trimmed" } })
end)

test('a member line whose string value was cut with a count that has a thousands separator, `  "t": "0123456789",  … 37,907 more characters`, has exactly three spans, key 2–5, string 7–19 then trimmed 22–48: the line\'s comma is in no span, and the comma of the count is in the trimmed span', function()
  assert_spans('  "t": "0123456789",  … 37,907 more characters', {
    { start_column = 2, end_column = 5, kind = "key" },
    { start_column = 7, end_column = 19, kind = "string" },
    { start_column = 22, end_column = 48, kind = "trimmed" },
  })
end)

test('a cut string that is the whole record with a count that has a thousands separator, `"0123456789"  … 37,907 more characters`, has exactly two spans, string 0–12 then trimmed 14–40', function()
  assert_spans('"0123456789"  … 37,907 more characters', {
    { start_column = 0, end_column = 12, kind = "string" },
    { start_column = 14, end_column = 40, kind = "trimmed" },
  })
end)

test("on every line whose marker has a count with thousands separators, no span is of kind number, and the trimmed span holds the whole marker, the count's commas and digits included, up to the end of the line", function()
  ---@type { line: string, span_texts: string[], texts_outside_spans: string[] }[]
  local lines_with_thousands_separators = {
    { line = "    … 9,979 more items", span_texts = { "… 9,979 more items" }, texts_outside_spans = { "    ", "" } },
    { line = "  … 12,345,678 more items", span_texts = { "… 12,345,678 more items" }, texts_outside_spans = { "  ", "" } },
    { line = '  "t": "0123456789",  … 37,907 more characters', span_texts = { '"t"', '"0123456789"', "… 37,907 more characters" }, texts_outside_spans = { "  ", ": ", ",  ", "" } },
    { line = '"0123456789"  … 37,907 more characters', span_texts = { '"0123456789"', "… 37,907 more characters" }, texts_outside_spans = { "", "  ", "" } },
  }
  for _, cut in ipairs(lines_with_thousands_separators) do
    for _, span in ipairs(spans_of_listed_kinds(cut.line)) do
      assert_eq(span.kind ~= "number", true, ("%s, a number span at %d–%d:"):format(vim.inspect(cut.line), span.start_column, span.end_column))
    end
    assert_texts_in_and_outside_spans(cut.line, cut.span_texts, cut.texts_outside_spans)
  end
end)

test('a member line whose string value holds a colon, `  "k": "a: b"`, has exactly two spans, key 2–5 then string 7–13: the colon inside the value makes no key and does not split the string', function()
  assert_spans('  "k": "a: b"', {
    { start_column = 2, end_column = 5, kind = "key" },
    { start_column = 7, end_column = 13, kind = "string" },
  })
end)

test('a member line whose string value holds an escaped quote then a colon, `  "k": "x\\": y",`, has exactly two spans, key 2–5 then string 7–15: the string runs past the escaped quote to its own closing quote, and the line\'s comma is in neither', function()
  assert_spans('  "k": "x\\": y",', {
    { start_column = 2, end_column = 5, kind = "key" },
    { start_column = 7, end_column = 15, kind = "string" },
  })
end)

test('an item of an array that is a string holding a colon, `  "a: b",`, has exactly one span, string 2–8, and no key span', function()
  assert_spans('  "a: b",', { { start_column = 2, end_column = 8, kind = "string" } })
end)

test('an item of an array that is a string holding an escaped quote then a colon, `  "x\\": y"`, has exactly one span, string 2–10, and no key span: the escaped quote followed by a colon does not end the string', function()
  assert_spans('  "x\\": y"', { { start_column = 2, end_column = 10, kind = "string" } })
end)

test('a string holding a colon that is the whole record, `"a: b"`, has exactly one span, string 0–6, and no key span', function()
  assert_spans('"a: b"', { { start_column = 0, end_column = 6, kind = "string" } })
end)

test("on every line whose value holds a colon, a member line has exactly one key span and an item of an array or the whole record none, and each string span holds the whole string, its colon included, up to its own closing quote", function()
  ---@type { line: string, key_spans: integer, span_texts: string[], texts_outside_spans: string[] }[]
  local lines_whose_value_holds_a_colon = {
    { line = '  "k": "a: b"', key_spans = 1, span_texts = { '"k"', '"a: b"' }, texts_outside_spans = { "  ", ": ", "" } },
    { line = '  "k": "x\\": y",', key_spans = 1, span_texts = { '"k"', '"x\\": y"' }, texts_outside_spans = { "  ", ": ", "," } },
    { line = '  "a: b",', key_spans = 0, span_texts = { '"a: b"' }, texts_outside_spans = { "  ", "," } },
    { line = '  "x\\": y"', key_spans = 0, span_texts = { '"x\\": y"' }, texts_outside_spans = { "  ", "" } },
    { line = '"a: b"', key_spans = 0, span_texts = { '"a: b"' }, texts_outside_spans = { "", "" } },
  }
  for _, colon_line in ipairs(lines_whose_value_holds_a_colon) do
    assert_eq(#spans_of_kind(colon_line.line, "key"), colon_line.key_spans, vim.inspect(colon_line.line) .. ", how many key spans:")
    assert_texts_in_and_outside_spans(colon_line.line, colon_line.span_texts, colon_line.texts_outside_spans)
  end
end)

test('a member line whose string value holds escaped quotes and a comma, `  "k": "say \\"hi\\", ok",`, has exactly two spans, key 2–5 then string 7–23: neither escaped quote ends the string, and the line\'s comma is in neither', function()
  assert_spans('  "k": "say \\"hi\\", ok",', {
    { start_column = 2, end_column = 5, kind = "key" },
    { start_column = 7, end_column = 23, kind = "string" },
  })
end)

test('a member line whose string value ends in an escaped backslash, `  "k": "a\\\\",`, has exactly two spans, key 2–5 then string 7–12: the escaped backslash does not stop the quote after it from ending the string', function()
  assert_spans('  "k": "a\\\\",', {
    { start_column = 2, end_column = 5, kind = "key" },
    { start_column = 7, end_column = 12, kind = "string" },
  })
end)

test('a member line whose key is an escaped backslash and whose value is an escaped backslash then an escaped quote, `  "\\\\": "\\\\\\""`, has exactly two spans, key 2–6 then string 8–14: the key ends at the quote after its escaped backslash, and the value\'s escaped quote does not end the value', function()
  assert_spans('  "\\\\": "\\\\\\""', {
    { start_column = 2, end_column = 6, kind = "key" },
    { start_column = 8, end_column = 14, kind = "string" },
  })
end)

test('a member line whose key holds two escaped quotes and a colon, `  "k\\": \\"": "v"`, has exactly two spans, key 2–11 then string 13–16: the escaped quote followed by a colon does not end the key', function()
  assert_spans('  "k\\": \\"": "v"', {
    { start_column = 2, end_column = 11, kind = "key" },
    { start_column = 13, end_column = 16, kind = "string" },
  })
end)

test("on every line whose key or string value holds escaped quotes or backslashes, each span starts on a quote and ends just after the quote that closes that string, and the line's comma, when it has one, is in no span", function()
  ---@type { line: string, span_texts: string[], texts_outside_spans: string[] }[]
  local lines_holding_escapes = {
    { line = '  "k": "say \\"hi\\", ok",', span_texts = { '"k"', '"say \\"hi\\", ok"' }, texts_outside_spans = { "  ", ": ", "," } },
    { line = '  "k": "a\\\\",', span_texts = { '"k"', '"a\\\\"' }, texts_outside_spans = { "  ", ": ", "," } },
    { line = '  "\\\\": "\\\\\\""', span_texts = { '"\\\\"', '"\\\\\\""' }, texts_outside_spans = { "  ", ": ", "" } },
    { line = '  "k\\": \\"": "v"', span_texts = { '"k\\": \\""', '"v"' }, texts_outside_spans = { "  ", ": ", "" } },
  }
  for _, line_holding_escapes in ipairs(lines_holding_escapes) do
    assert_texts_in_and_outside_spans(line_holding_escapes.line, line_holding_escapes.span_texts, line_holding_escapes.texts_outside_spans)
  end
end)

test('a member line whose string value holds `…`, `  "k": "a…b",`, has exactly two spans, key 2–5 then string 7–14: the `…` is part of the string and starts no trimmed span', function()
  assert_spans('  "k": "a…b",', {
    { start_column = 2, end_column = 5, kind = "key" },
    { start_column = 7, end_column = 14, kind = "string" },
  })
end)

test('an item of an array that is a string reading like an array\'s marker line, `  "… 3 more items",`, has exactly one span, string 2–20: a string that reads like a marker is a string', function()
  assert_spans('  "… 3 more items",', { { start_column = 2, end_column = 20, kind = "string" } })
end)

test('a member line whose key holds `…`, `  "a…": "b",`, has exactly two spans, key 2–8 then string 10–13: the `…` is part of the key and starts no trimmed span', function()
  assert_spans('  "a…": "b",', {
    { start_column = 2, end_column = 8, kind = "key" },
    { start_column = 10, end_column = 13, kind = "string" },
  })
end)

test('an item of an array that is a string holding `…` after an escaped quote, `  "a\\"…",`, has exactly one span, string 2–10: the escaped quote does not end the string, so the `…` stays inside it', function()
  assert_spans('  "a\\"…",', { { start_column = 2, end_column = 10, kind = "string" } })
end)

test('a member line whose cut string value holds `…` in its shown part, `  "t": "a…bcdefgh",  … 3 more characters`, has exactly three spans, key 2–5, string 7–20 then trimmed 23–44: the one trimmed span is the real marker', function()
  assert_spans('  "t": "a…bcdefgh",  … 3 more characters', {
    { start_column = 2, end_column = 5, kind = "key" },
    { start_column = 7, end_column = 20, kind = "string" },
    { start_column = 23, end_column = 44, kind = "trimmed" },
  })
end)

test('the lines of `["a…b","…",3,4]`, formatted with the small limits, hold one trimmed span in all, on the line `  … 1 more item`, and its items `  "a…b",` and `  "…",` are string 2–9 and string 2–7', function()
  local text = '["a…b","…",3,4]'
  local label = vim.inspect(text) .. " with small limits"
  local lines = json_formatter.format(text, SMALL_LIMITS)
  ---@type string[]
  local line_of_each_trimmed_span = {}
  for _, line in ipairs(lines) do
    for _ = 1, #spans_of_kind(line, "trimmed") do
      line_of_each_trimmed_span[#line_of_each_trimmed_span + 1] = line
    end
  end
  assert_deep_eq(line_of_each_trimmed_span, { "  … 1 more item" }, label .. ", the line of each trimmed span in its lines:")
  assert_eq(lines[2], '  "a…b",', label .. ", line 2:")
  assert_spans(lines[2], { { start_column = 2, end_column = 9, kind = "string" } })
  assert_eq(lines[3], '  "…",', label .. ", line 3:")
  assert_spans(lines[3], { { start_column = 2, end_column = 7, kind = "string" } })
end)

test("on every line whose string or key holds `…`, the `…` is inside that string's span: the four lines without a marker have no trimmed span, and the line of a cut string has exactly one, the real marker, from its `…` to the end of the line", function()
  ---@type { line: string, trimmed_spans: integer, span_texts: string[], texts_outside_spans: string[] }[]
  local lines_holding_ellipses_in_strings = {
    { line = '  "k": "a…b",', trimmed_spans = 0, span_texts = { '"k"', '"a…b"' }, texts_outside_spans = { "  ", ": ", "," } },
    { line = '  "… 3 more items",', trimmed_spans = 0, span_texts = { '"… 3 more items"' }, texts_outside_spans = { "  ", "," } },
    { line = '  "a…": "b",', trimmed_spans = 0, span_texts = { '"a…"', '"b"' }, texts_outside_spans = { "  ", ": ", "," } },
    { line = '  "a\\"…",', trimmed_spans = 0, span_texts = { '"a\\"…"' }, texts_outside_spans = { "  ", "," } },
    { line = '  "t": "a…bcdefgh",  … 3 more characters', trimmed_spans = 1, span_texts = { '"t"', '"a…bcdefgh"', "… 3 more characters" }, texts_outside_spans = { "  ", ": ", ",  ", "" } },
  }
  for _, line_holding_ellipses in ipairs(lines_holding_ellipses_in_strings) do
    assert_eq(#spans_of_kind(line_holding_ellipses.line, "trimmed"), line_holding_ellipses.trimmed_spans, vim.inspect(line_holding_ellipses.line) .. ", how many trimmed spans:")
    assert_texts_in_and_outside_spans(line_holding_ellipses.line, line_holding_ellipses.span_texts, line_holding_ellipses.texts_outside_spans)
  end
end)

test('an item of an array that is a string holding brackets and a comma, `  "[1,2]",`, has exactly one span, string 2–9: the brackets and the comma inside it do not end the string, and its digits are no number span', function()
  assert_spans('  "[1,2]",', { { start_column = 2, end_column = 9, kind = "string" } })
end)

test('an item of an array that is a string holding a closing bracket, a comma and an opening bracket, `  "],[",`, has exactly one span, string 2–7: the closing bracket does not end the string, and only the comma after its closing quote is the line\'s', function()
  assert_spans('  "],[",', { { start_column = 2, end_column = 7, kind = "string" } })
end)

test('a member line whose string value holds braces and a comma, `  "k": "{,}"`, has exactly two spans, key 2–5 then string 7–12: the braces and the comma are part of the string', function()
  assert_spans('  "k": "{,}"', {
    { start_column = 2, end_column = 5, kind = "key" },
    { start_column = 7, end_column = 12, kind = "string" },
  })
end)

test('a member line whose string value is a closing brace, `  "k": "}",`, has exactly two spans, key 2–5 then string 7–10: the brace inside the string is not the line\'s punctuation, and the line\'s comma is in neither', function()
  assert_spans('  "k": "}",', {
    { start_column = 2, end_column = 5, kind = "key" },
    { start_column = 7, end_column = 10, kind = "string" },
  })
end)

test("on every line whose string holds brackets, braces or commas, no span is of kind number, and each string span holds the whole string, the commas inside it included, up to its own closing quote, and the line's comma, when it has one, is in no span", function()
  ---@type { line: string, span_texts: string[], texts_outside_spans: string[] }[]
  local lines_holding_brackets_braces_or_commas = {
    { line = '  "[1,2]",', span_texts = { '"[1,2]"' }, texts_outside_spans = { "  ", "," } },
    { line = '  "],[",', span_texts = { '"],["' }, texts_outside_spans = { "  ", "," } },
    { line = '  "k": "{,}"', span_texts = { '"k"', '"{,}"' }, texts_outside_spans = { "  ", ": ", "" } },
    { line = '  "k": "}",', span_texts = { '"k"', '"}"' }, texts_outside_spans = { "  ", ": ", "," } },
  }
  for _, line_holding_brackets_braces_or_commas in ipairs(lines_holding_brackets_braces_or_commas) do
    assert_eq(#spans_of_kind(line_holding_brackets_braces_or_commas.line, "number"), 0, vim.inspect(line_holding_brackets_braces_or_commas.line) .. ", how many number spans:")
    assert_texts_in_and_outside_spans(line_holding_brackets_braces_or_commas.line, line_holding_brackets_braces_or_commas.span_texts, line_holding_brackets_braces_or_commas.texts_outside_spans)
  end
end)

test('a member line whose value is a quoted number, `  "k": "1",`, has exactly two spans, key 2–5 then string 7–10: the quotes decide the kind, and the line has no number span', function()
  assert_spans('  "k": "1",', {
    { start_column = 2, end_column = 5, kind = "key" },
    { start_column = 7, end_column = 10, kind = "string" },
  })
end)

test('a member line whose value is a quoted number with a sign, a fraction and an exponent, `  "k": "-1.5e3"`, has exactly two spans, key 2–5 then string 7–15, and no number span', function()
  assert_spans('  "k": "-1.5e3"', {
    { start_column = 2, end_column = 5, kind = "key" },
    { start_column = 7, end_column = 15, kind = "string" },
  })
end)

test('an item of an array that is a string reading like a literal, `  "null"` or `  "true",`, has exactly one span, string 2–8, its quotes included, and no literal span', function()
  for _, line in ipairs({ '  "null"', '  "true",' }) do
    assert_spans(line, { { start_column = 2, end_column = 8, kind = "string" } })
  end
end)

test('a string reading like a literal that is the whole record, `"false"`, has exactly one span, string 0–7, and no literal span', function()
  assert_spans('"false"', { { start_column = 0, end_column = 7, kind = "string" } })
end)

test('a member line whose value is the number 1, `  "k": 1,`, and the same line with the value quoted, `  "k": "1",`, differ in their second span: number 7–8 for the first, string 7–10 for the second', function()
  assert_spans('  "k": 1,', {
    { start_column = 2, end_column = 5, kind = "key" },
    { start_column = 7, end_column = 8, kind = "number" },
  })
  assert_spans('  "k": "1",', {
    { start_column = 2, end_column = 5, kind = "key" },
    { start_column = 7, end_column = 10, kind = "string" },
  })
end)

test('an item of an array that is null, `  null`, and the same item quoted, `  "null"`, differ the same way: literal 2–6 for the first, string 2–8 for the second', function()
  assert_spans("  null", { { start_column = 2, end_column = 6, kind = "literal" } })
  assert_spans('  "null"', { { start_column = 2, end_column = 8, kind = "string" } })
end)

test("on every line whose string looks like a number or a literal, no span is of kind number or literal, each string span holds the whole string, its quotes included, and the line's comma, when it has one, is in no span", function()
  ---@type { line: string, span_texts: string[], texts_outside_spans: string[] }[]
  local lines_of_quoted_values = {
    { line = '  "k": "1",', span_texts = { '"k"', '"1"' }, texts_outside_spans = { "  ", ": ", "," } },
    { line = '  "k": "-1.5e3"', span_texts = { '"k"', '"-1.5e3"' }, texts_outside_spans = { "  ", ": ", "" } },
    { line = '  "null"', span_texts = { '"null"' }, texts_outside_spans = { "  ", "" } },
    { line = '  "true",', span_texts = { '"true"' }, texts_outside_spans = { "  ", "," } },
    { line = '"false"', span_texts = { '"false"' }, texts_outside_spans = { "", "" } },
  }
  for _, line_of_quoted_value in ipairs(lines_of_quoted_values) do
    assert_eq(#spans_of_kind(line_of_quoted_value.line, "number"), 0, vim.inspect(line_of_quoted_value.line) .. ", how many number spans:")
    assert_eq(#spans_of_kind(line_of_quoted_value.line, "literal"), 0, vim.inspect(line_of_quoted_value.line) .. ", how many literal spans:")
    assert_texts_in_and_outside_spans(line_of_quoted_value.line, line_of_quoted_value.span_texts, line_of_quoted_value.texts_outside_spans)
  end
end)

test('a member line whose number value has a sign, a fraction and an exponent with its own sign, `  "n": -1.5e+10`, has exactly two spans, key 2–5 then number 7–15: the sign, the point and the exponent are all inside the one number span', function()
  assert_spans('  "n": -1.5e+10', {
    { start_column = 2, end_column = 5, kind = "key" },
    { start_column = 7, end_column = 15, kind = "number" },
  })
end)

test('a member line whose number value keeps a trailing zero, `  "n": 18.40,`, has exactly two spans, key 2–5 then number 7–12: the trailing zero is in the number span, and the line\'s comma is in neither', function()
  assert_spans('  "n": 18.40,', {
    { start_column = 2, end_column = 5, kind = "key" },
    { start_column = 7, end_column = 12, kind = "number" },
  })
end)

test("an item of an array that is a number with an upper-case exponent with its own sign, `  1E+2`, has exactly one span, number 2–6", function()
  assert_spans("  1E+2", { { start_column = 2, end_column = 6, kind = "number" } })
end)

test("an item of an array that is a number with a fraction and a negative exponent, `  1.2e-3`, has exactly one span, number 2–8", function()
  assert_spans("  1.2e-3", { { start_column = 2, end_column = 8, kind = "number" } })
end)

test("an item of an array that is minus zero, `  -0,`, has exactly one span, number 2–4: the span starts at the minus sign, and the line's comma is in no span", function()
  assert_spans("  -0,", { { start_column = 2, end_column = 4, kind = "number" } })
end)

test("an item of an array that is an integer of twenty digits, `  12345678901234567890,`, has exactly one span, number 2–22, over every digit as written, and the line's comma is in no span", function()
  assert_spans("  12345678901234567890,", { { start_column = 2, end_column = 22, kind = "number" } })
end)

test("on every line whose number has a sign, a fraction, an exponent or twenty digits, exactly one span is of kind number and it holds the whole number as written, and the line's comma, when it has one, is in no span", function()
  ---@type { line: string, span_texts: string[], texts_outside_spans: string[] }[]
  local lines_of_numbers_as_written = {
    { line = '  "n": -1.5e+10', span_texts = { '"n"', "-1.5e+10" }, texts_outside_spans = { "  ", ": ", "" } },
    { line = '  "n": 18.40,', span_texts = { '"n"', "18.40" }, texts_outside_spans = { "  ", ": ", "," } },
    { line = "  1E+2", span_texts = { "1E+2" }, texts_outside_spans = { "  ", "" } },
    { line = "  1.2e-3", span_texts = { "1.2e-3" }, texts_outside_spans = { "  ", "" } },
    { line = "  -0,", span_texts = { "-0" }, texts_outside_spans = { "  ", "," } },
    { line = "  12345678901234567890,", span_texts = { "12345678901234567890" }, texts_outside_spans = { "  ", "," } },
  }
  for _, line_of_number in ipairs(lines_of_numbers_as_written) do
    assert_eq(#spans_of_kind(line_of_number.line, "number"), 1, vim.inspect(line_of_number.line) .. ", how many number spans:")
    assert_texts_in_and_outside_spans(line_of_number.line, line_of_number.span_texts, line_of_number.texts_outside_spans)
  end
end)

test('a member line whose key and string value are both empty, `  "": ""`, has exactly two spans, key 2–4 then string 6–8: each holds its two quotes and nothing else, and the empty key is still a key', function()
  assert_spans('  "": ""', {
    { start_column = 2, end_column = 4, kind = "key" },
    { start_column = 6, end_column = 8, kind = "string" },
  })
end)

test('a member line whose key and string value are both empty, followed by the line\'s comma, `  "": "",`, has the same two spans, key 2–4 then string 6–8: the comma is in neither', function()
  assert_spans('  "": "",', {
    { start_column = 2, end_column = 4, kind = "key" },
    { start_column = 6, end_column = 8, kind = "string" },
  })
end)

test('an item of an array that is the empty string, `  "",`, has exactly one span, string 2–4, and no key span: the line\'s comma is in no span', function()
  assert_spans('  "",', { { start_column = 2, end_column = 4, kind = "string" } })
end)

test('the empty string that is the whole record, `""`, has exactly one span, string 0–2', function()
  assert_spans('""', { { start_column = 0, end_column = 2, kind = "string" } })
end)

test("on every line holding the empty string or the empty key, every span is two bytes long and holds exactly its two quotes, and the indentation, the colon, the space after it and the line's comma are in no span", function()
  ---@type { line: string, span_texts: string[], texts_outside_spans: string[] }[]
  local lines_holding_the_empty_string = {
    { line = '  "": ""', span_texts = { '""', '""' }, texts_outside_spans = { "  ", ": ", "" } },
    { line = '  "": "",', span_texts = { '""', '""' }, texts_outside_spans = { "  ", ": ", "," } },
    { line = '  "",', span_texts = { '""' }, texts_outside_spans = { "  ", "," } },
    { line = '""', span_texts = { '""' }, texts_outside_spans = { "", "" } },
  }
  for _, line_holding_the_empty_string in ipairs(lines_holding_the_empty_string) do
    for position, span in ipairs(spans_of_listed_kinds(line_holding_the_empty_string.line)) do
      assert_eq(span.end_column - span.start_column, 2, ("%s, span %d, its length in bytes:"):format(vim.inspect(line_holding_the_empty_string.line), position))
    end
    assert_texts_in_and_outside_spans(line_holding_the_empty_string.line, line_holding_the_empty_string.span_texts, line_holding_the_empty_string.texts_outside_spans)
  end
end)

test('a member line whose key, string value and marker hold characters of more than one byte, `  "é": "ü",  … 3 more characters`, has exactly three spans, key 2–6, string 8–12 then trimmed 15–36: the columns count bytes, where counting characters would give key 2–5, string 7–10 then trimmed 13–32', function()
  assert_spans('  "é": "ü",  … 3 more characters', {
    { start_column = 2, end_column = 6, kind = "key" },
    { start_column = 8, end_column = 12, kind = "string" },
    { start_column = 15, end_column = 36, kind = "trimmed" },
  })
end)

test('a member line whose key and string value hold characters of three and four bytes, `  "日本": "✓😀",`, has exactly two spans, key 2–10 then string 12–21: the columns count bytes, where counting characters would give key 2–6 then string 8–12', function()
  assert_spans('  "日本": "✓😀",', {
    { start_column = 2, end_column = 10, kind = "key" },
    { start_column = 12, end_column = 21, kind = "string" },
  })
end)

--- Lines whose keys, strings and marker hold characters of more than one
--- byte, where byte columns and character columns differ: a cut string and
--- its marker after the line's comma, and a member line with the line's
--- comma and without; each with the token each span must hold, in order,
--- and the text it must leave before, between and after them (point 65).
---@type { line: string, span_texts: string[], texts_outside_spans: string[] }[]
local lines_holding_multi_byte_characters = {
  { line = '  "é": "ü",  … 3 more characters', span_texts = { '"é"', '"ü"', "… 3 more characters" }, texts_outside_spans = { "  ", ": ", ",  ", "" } },
  { line = '  "日本": "✓😀",', span_texts = { '"日本"', '"✓😀"' }, texts_outside_spans = { "  ", ": ", "," } },
  { line = '  "日本": "✓😀"', span_texts = { '"日本"', '"✓😀"' }, texts_outside_spans = { "  ", ": ", "" } },
}

test("on every line holding characters of more than one byte, the bytes from a span's start column up to, not including, its end column are exactly its token, and the end column minus the start column is the token's length in bytes", function()
  for _, line_holding_multi_byte_characters in ipairs(lines_holding_multi_byte_characters) do
    assert_texts_in_and_outside_spans(line_holding_multi_byte_characters.line, line_holding_multi_byte_characters.span_texts, line_holding_multi_byte_characters.texts_outside_spans)
    for position, span in ipairs(spans_of_listed_kinds(line_holding_multi_byte_characters.line)) do
      assert_eq(span.end_column - span.start_column, #line_holding_multi_byte_characters.span_texts[position], ("%s, span %d, its length in bytes:"):format(vim.inspect(line_holding_multi_byte_characters.line), position))
    end
  end
end)

test("the trimmed span of `  \"é\": \"ü\",  … 3 more characters` is 21 bytes long, the marker's length in bytes, although the marker has 19 characters: its `…` is three bytes", function()
  local line = '  "é": "ü",  … 3 more characters'
  local trimmed_spans = spans_of_kind(line, "trimmed")
  assert_eq(#trimmed_spans, 1, vim.inspect(line) .. ", how many trimmed spans:")
  assert_eq(trimmed_spans[1].end_column - trimmed_spans[1].start_column, 21, vim.inspect(line) .. ", the length of the trimmed span in bytes:")
  assert_eq(vim.fn.strchars(line:sub(trimmed_spans[1].start_column + 1, trimmed_spans[1].end_column)), 19, vim.inspect(line) .. ", the characters of the trimmed span:")
end)

test("with the lines holding characters of more than one byte in a buffer, asking the editor for the text between each span's two columns returns that span's token", function()
  ---@type string[]
  local lines = {}
  for _, line_holding_multi_byte_characters in ipairs(lines_holding_multi_byte_characters) do
    lines[#lines + 1] = line_holding_multi_byte_characters.line
  end
  local buffer = vim.api.nvim_create_buf(false, true)
  local has_returned, error_value = pcall(function()
    vim.api.nvim_buf_set_lines(buffer, 0, -1, true, lines)
    for line_number, line_holding_multi_byte_characters in ipairs(lines_holding_multi_byte_characters) do
      local spans = spans_of_listed_kinds(line_holding_multi_byte_characters.line)
      assert_eq(#spans, #line_holding_multi_byte_characters.span_texts, vim.inspect(line_holding_multi_byte_characters.line) .. ", how many spans:")
      for position, span in ipairs(spans) do
        local has_returned_text, text_in_buffer = pcall(vim.api.nvim_buf_get_text, buffer, line_number - 1, span.start_column, line_number - 1, span.end_column, {})
        assert_eq(has_returned_text, true, ("%s, span %d, the editor raised getting the text between its columns: %s"):format(vim.inspect(line_holding_multi_byte_characters.line), position, tostring(text_in_buffer)))
        assert_deep_eq(text_in_buffer, { line_holding_multi_byte_characters.span_texts[position] }, ("%s, span %d, the text the editor returns between its columns:"):format(vim.inspect(line_holding_multi_byte_characters.line), position))
      end
    end
  end)
  vim.api.nvim_buf_delete(buffer, { force = true }) -- finally: the buffer goes whether or not an assert raised
  if not has_returned then
    error(error_value, 0)
  end
end)

test("on every line holding characters of more than one byte, no span ends beyond the line's byte length, and on a line that does not end in the line's comma the last span ends exactly there", function()
  for _, line_holding_multi_byte_characters in ipairs(lines_holding_multi_byte_characters) do
    local spans = spans_of_listed_kinds(line_holding_multi_byte_characters.line)
    assert_eq(#spans, #line_holding_multi_byte_characters.span_texts, vim.inspect(line_holding_multi_byte_characters.line) .. ", how many spans:")
    for position, span in ipairs(spans) do
      assert_eq(span.end_column <= #line_holding_multi_byte_characters.line, true, ("%s, span %d ends at %d, beyond the line's byte length, %d:"):format(vim.inspect(line_holding_multi_byte_characters.line), position, span.end_column, #line_holding_multi_byte_characters.line))
    end
    if line_holding_multi_byte_characters.line:sub(-1) ~= "," then
      assert_eq(spans[#spans].end_column, #line_holding_multi_byte_characters.line, vim.inspect(line_holding_multi_byte_characters.line) .. ", the end of the last span against the line's byte length:")
    end
  end
end)

test("the formatter exposes its kinds by name as one list holding exactly key, string, number, literal and trimmed, each once", function()
  local kinds = json_formatter.TOKEN_KINDS
  assert_eq(vim.islist(kinds), true, "the formatter's kinds are a list: " .. vim.inspect(kinds))
  ---@type string[]
  local sorted_kinds = vim.list_extend({}, kinds)
  table.sort(sorted_kinds)
  assert_deep_eq(sorted_kinds, { "key", "literal", "number", "string", "trimmed" }, "the formatter's kinds, sorted:")
end)

test("every kind the formatter lists is the kind of a span of some line: key and string on a member line with a string value, number on one with a number value, literal on one with true, and trimmed on an array's marker line", function()
  ---@type table<string, string>
  local line_of_kind = {
    key = '  "name": "ada"',
    string = '  "name": "ada"',
    number = '  "n": 42',
    literal = '  "b": true,',
    trimmed = "  … 2 more items",
  }
  for _, kind in ipairs(json_formatter.TOKEN_KINDS) do
    local line = line_of_kind[kind]
    assert_eq(line ~= nil, true, ("the kind %s, a line in this case that returns a span of it:"):format(vim.inspect(kind)))
    assert_eq(#spans_of_kind(line, kind), 1, ("%s, how many spans of kind %s:"):format(vim.inspect(line), kind))
  end
end)

--- A record that, formatted with the small limits, gives lines holding spans
--- of every kind: a key and its string value both cut, a cut string with its
--- marker, a number with a sign and an exponent, true and null, a cut array,
--- an object and an empty array as members' values (points 67 and 71).
local record_of_every_span_kind = '{"0123456789abcdef":"0123456789XYZ","t":"0123456789abc","n":-1.5e+10,"b":true,"z":null,"list":[1,"two",3,4,5],"o":{"k":"v"},"e":[],"s":"short"}'

test("classifying the same line twice returns equal spans, on every line of a record formatted with the small limits", function()
  local label = vim.inspect(record_of_every_span_kind) .. " with small limits"
  for position, line in ipairs((json_formatter.format(record_of_every_span_kind, SMALL_LIMITS))) do
    local first_spans = spans_of_listed_kinds(line)
    assert_deep_eq(spans_of_listed_kinds(line), first_spans, ("%s, line %d, %s, classified a second time:"):format(label, position, vim.inspect(line)))
  end
end)

test("the lines of a record formatted with the small limits get the same spans classified in order, in reverse order, and each alone in a freshly loaded copy of the formatter", function()
  local label = vim.inspect(record_of_every_span_kind) .. " with small limits"
  local lines = json_formatter.format(record_of_every_span_kind, SMALL_LIMITS)
  ---@type JsonSpan[][]
  local spans_in_order = {}
  for position, line in ipairs(lines) do
    spans_in_order[position] = spans_of_listed_kinds(line)
  end
  ---@type JsonSpan[][]
  local spans_in_reverse_order = {}
  for position = #lines, 1, -1 do
    spans_in_reverse_order[position] = spans_of_listed_kinds(lines[position])
  end
  ---@type table<string, boolean>
  local is_kind_found = {}
  for position, line in ipairs(lines) do
    ---@module "andrew.jsonl.json_formatter"
    local fresh_formatter = dofile(json_formatter_path)
    local spans_alone = fresh_formatter.spans(line)
    local line_label = ("%s, line %d, %s"):format(label, position, vim.inspect(line))
    assert_deep_eq(spans_in_order[position], spans_alone, line_label .. ", classified in order against alone in a freshly loaded copy:")
    assert_deep_eq(spans_in_reverse_order[position], spans_alone, line_label .. ", classified in reverse order against alone in a freshly loaded copy:")
    for _, span in ipairs(spans_alone) do
      is_kind_found[span.kind] = true
    end
  end
  for _, kind in ipairs(json_formatter.TOKEN_KINDS) do
    assert_eq(is_kind_found[kind], true, ("%s, a span of kind %s in its lines:"):format(label, kind))
  end
end)

test('a freshly loaded copy of the formatter that has formatted nothing gives `  "name": "ada"`, `  "n": 42`, `  "b": true,`, a cut string with its marker and an array\'s marker line the spans points 44, 45, 46, 53 and 52 give them', function()
  ---@type { line: string, spans: JsonSpan[] }[]
  local lines_with_their_spans = {
    { line = '  "name": "ada"', spans = SPANS_OF_NAME_ADA },
    { line = '  "n": 42', spans = SPANS_OF_N_42 },
    { line = '  "b": true,', spans = { { start_column = 2, end_column = 5, kind = "key" }, { start_column = 7, end_column = 11, kind = "literal" } } },
    {
      line = '  "t": "0123456789",  … 3 more characters',
      spans = {
        { start_column = 2, end_column = 5, kind = "key" },
        { start_column = 7, end_column = 19, kind = "string" },
        { start_column = 22, end_column = 43, kind = "trimmed" },
      },
    },
    { line = "    … 2 more items", spans = { { start_column = 4, end_column = 20, kind = "trimmed" } } },
  }
  for _, line_with_its_spans in ipairs(lines_with_their_spans) do
    ---@module "andrew.jsonl.json_formatter"
    local fresh_formatter = dofile(json_formatter_path)
    assert_deep_eq(fresh_formatter.spans(line_with_its_spans.line), line_with_its_spans.spans, vim.inspect(line_with_its_spans.line) .. ", spans from a freshly loaded copy that has formatted nothing:")
  end
end)

test("classifying a record's lines between two format calls on the same text changes neither call's lines nor its trimmed places", function()
  local label = vim.inspect(record_of_every_span_kind) .. " with small limits, formatted by a freshly loaded copy"
  ---@module "andrew.jsonl.json_formatter"
  local fresh_formatter = dofile(json_formatter_path)
  local first_lines, first_trimmed_places = fresh_formatter.format(record_of_every_span_kind, SMALL_LIMITS)
  local lines_before_classifying = vim.deepcopy(first_lines)
  for _, line in ipairs(first_lines) do
    fresh_formatter.spans(line)
  end
  local second_lines, second_trimmed_places = fresh_formatter.format(record_of_every_span_kind, SMALL_LIMITS)
  assert_deep_eq(first_lines, lines_before_classifying, label .. ", the first call's lines after classifying them:")
  assert_deep_eq(second_lines, lines_before_classifying, label .. ", the second call's lines against the first's:")
  assert_eq(first_trimmed_places, 4, label .. ", the first call's trimmed places:")
  assert_eq(second_trimmed_places, 4, label .. ", the second call's trimmed places:")
end)

test("each call returns a new list: changing a returned list or a span in it does not change what the next call returns for the same line", function()
  for _, line in ipairs({ '  "t": "0123456789",  … 3 more characters', "    … 2 more items", "  },", "" }) do
    local returned_spans = spans_of_listed_kinds(line)
    local spans_as_returned = vim.deepcopy(returned_spans)
    local next_spans = spans_of_listed_kinds(line)
    for _, span in ipairs(returned_spans) do
      span.start_column, span.end_column, span.kind = span.start_column + 100, span.end_column + 100, "number"
    end
    returned_spans[#returned_spans + 1] = { start_column = 0, end_column = 1, kind = "key" }
    assert_deep_eq(next_spans, spans_as_returned, vim.inspect(line) .. ", what the next call returned, after the list the call before it returned was changed:")
    assert_deep_eq(spans_of_listed_kinds(line), spans_as_returned, vim.inspect(line) .. ", classified again after the list an earlier call returned was changed:")
  end
end)

test("classifying 100,000 different lines and dropping their spans leaves the heap, once collections stop shrinking it, within 64 KB of where it was: nothing is kept per line", function()
  local LINES_TO_CLASSIFY = 100000
  local KEPT_HEAP_BOUND_KILOBYTES = 64
  ---@type string[]
  local line_shapes = { '  "key %d": "value",', '  "n": %d,', '    "item %d"', '  "s%d": "0123456789",  … 3 more characters', '  "b%d": true' }
  --- The heap once collections stop shrinking it: each collection gives back
  --- only part of the buffers earlier cases grew, so one is not enough.
  ---@return number heap_kilobytes
  local function settled_heap_kilobytes()
    local heap_kilobytes, previous_heap_kilobytes = collectgarbage("count"), math.huge
    while heap_kilobytes < previous_heap_kilobytes do
      collectgarbage("collect")
      previous_heap_kilobytes, heap_kilobytes = heap_kilobytes, collectgarbage("count")
    end
    return heap_kilobytes
  end
  local heap_before = settled_heap_kilobytes()
  for position = 1, LINES_TO_CLASSIFY do
    json_formatter.spans(line_shapes[position % #line_shapes + 1]:format(position))
  end
  local heap_growth_kilobytes = settled_heap_kilobytes() - heap_before
  assert_eq(heap_growth_kilobytes <= KEPT_HEAP_BOUND_KILOBYTES, true, ("heap growth after classifying %d different lines, dropping their spans and collecting until collections stop shrinking the heap: %.1f KB, against a bound of %d KB;"):format(LINES_TO_CLASSIFY, heap_growth_kilobytes, KEPT_HEAP_BOUND_KILOBYTES))
end)

test("a member line whose value is a string of 2,000 x followed by the line's comma and its marker, `… 37,907 more characters`, has exactly three spans, key 2–5, string 7–2,009 then trimmed 2,012–2,038: the string ends at its closing quote and the marker at the end of the line", function()
  local line = '  "t": "' .. ("x"):rep(2000) .. '",  … 37,907 more characters'
  local label = "the member line whose value is a string of 2,000 x followed by its marker"
  assert_eq(#line, 2038, label .. ", its length in bytes:")
  assert_deep_eq(json_formatter.spans(line), {
    { start_column = 2, end_column = 5, kind = "key" },
    { start_column = 7, end_column = 2009, kind = "string" },
    { start_column = 2012, end_column = 2038, kind = "trimmed" },
  }, label .. ", spans:")
end)

--- Two member lines whose string value has a megabyte between its quotes,
--- 1,048,576 bytes, followed by the line's comma: one of plain characters,
--- and one made only of `\n` escapes, 524,288 of them, whose end is found
--- one escape at a time (point 68). Each has a name for a failure; the
--- lines themselves are never printed.
---@type { name: string, line: string }[]
local member_lines_of_a_megabyte_string = {
  { name = "the member line whose value is a string of 1,048,576 x", line = '  "t": "' .. ("x"):rep(1024 * 1024) .. '",' },
  { name = "the member line whose value is a string of 524,288 \\n escapes", line = '  "t": "' .. ("\\n"):rep(512 * 1024) .. '",' },
}

test("a member line whose value is a string of a megabyte, of plain characters or only of \\n escapes, has exactly two spans, key 2–5 then string 7–1,048,585: the string span starts at its opening quote and ends just after its closing quote, before the line's comma", function()
  for _, long_line in ipairs(member_lines_of_a_megabyte_string) do
    assert_eq(#long_line.line, 1048586, long_line.name .. ", its length in bytes:")
    assert_deep_eq(json_formatter.spans(long_line.line), {
      { start_column = 2, end_column = 5, kind = "key" },
      { start_column = 7, end_column = 1048585, kind = "string" },
    }, long_line.name .. ", spans:")
  end
end)

--- Asserts that classifying each line of `long_lines` returns and allocates
--- at most 64 KB more than classifying `short_line`, which returns too, each
--- heap growth measured as point 31's is (points 68 and 70). A long line is
--- named in a failure by its name, never printed; a failure gives both
--- growths and the bound.
---@param short_line string the short line to compare with, printed in a failure
---@param long_lines { name: string, line: string }[] the long lines, each with the name a failure gives it
local function assert_long_lines_classified_without_copying(short_line, long_lines)
  local GROWTH_BOUND_KILOBYTES = 64
  local has_short_returned, short_error_text, short_growth = heap_growth_while(function()
    json_formatter.spans(short_line)
  end)
  assert_eq(has_short_returned, true, vim.inspect(short_line) .. " raised: " .. short_error_text)
  for _, long_line in ipairs(long_lines) do
    local has_long_returned, long_error_text, long_growth = heap_growth_while(function()
      json_formatter.spans(long_line.line)
    end)
    assert_eq(has_long_returned, true, long_line.name .. " raised: " .. long_error_text)
    assert_eq(
      long_growth - short_growth <= GROWTH_BOUND_KILOBYTES,
      true,
      ("heap growth classifying %s against %s: %.2f KB against %.2f KB, a bound of %d KB more;"):format(long_line.name, vim.inspect(short_line), long_growth, short_growth, GROWTH_BOUND_KILOBYTES)
    )
  end
end

test('classifying a member line whose value is a string of a megabyte, of plain characters or only of \\n escapes, allocates at most 64 KB more than classifying `  "t": "short",`: neither the line nor the string is copied', function()
  assert_long_lines_classified_without_copying('  "t": "short",', member_lines_of_a_megabyte_string)
end)

--- Asserts that classifying `line`, which need not be a line the formatter
--- returns, completes inside `pcall` within `INSTRUCTIONS_BEFORE_LOOPING`
--- instructions and returns a list of spans a caller can apply as they are
--- (point 69): each of a kind the formatter lists (point 66), starting at 0
--- or later, ending after it starts and at or before the line's byte
--- length, and starting at or after the end of the span before it. Which
--- spans the line gets is not checked. A failure starts with `label`.
---@param line string any line at all
---@param label string names the line in a failure
local function assert_spans_well_formed(line, label)
  local has_returned, spans = pcall_before_looping(json_formatter.spans, line)
  assert_eq(has_returned, true, label .. " raised: " .. tostring(spans))
  assert_eq(vim.islist(spans), true, label .. ", its spans are a list: " .. vim.inspect(spans))
  local previous_end_column = 0
  for position, span in ipairs(spans) do
    local span_label = ("%s, span %d, %s %s–%s,"):format(label, position, tostring(span.kind), tostring(span.start_column), tostring(span.end_column))
    assert_eq(vim.list_contains(json_formatter.TOKEN_KINDS, span.kind), true, span_label .. " its kind is one the formatter lists:")
    assert_eq(span.start_column >= 0, true, span_label .. " its start is at least 0:")
    assert_eq(span.end_column > span.start_column, true, span_label .. " its end is after its start:")
    assert_eq(span.end_column <= #line, true, ("%s its end is at most the line's byte length, %d:"):format(span_label, #line))
    assert_eq(span.start_column >= previous_end_column, true, ("%s it starts at or after the end of the span before it, %d:"):format(span_label, previous_end_column))
    previous_end_column = span.end_column
  end
end

test("a line the formatter does not produce, of plain words, a string that never closes, a key with nothing after its colon, a colon or a comma alone, two strings in a row, a value followed by more words, with or without a … among them, }}}, a … alone, a lone backslash ending a string, only quotes or bytes that are not UTF-8, is classified without raising or looping to spans a caller can apply as they are", function()
  for _, line in ipairs({
    "only plain words and not JSON",
    '  "a": "never closes',
    '"never closes',
    '  "a":',
    '  "a": ',
    '  "a": ,',
    ":",
    ",",
    "  ,",
    '"a" "b"',
    '  "a" "b",',
    '  "a": 1 more words',
    '  "a": 1 more … words  … x',
    "}}}",
    "…",
    '  "a": "ends in a lone backslash \\',
    '"',
    '"""',
    '""""',
    "\255\254",
    '  "a\255": "\195"',
    "\226\128",
  }) do
    assert_spans_well_formed(line, vim.inspect(line))
  end
end)

test("every line the formatter returns for the texts of points 17 and 42, with the small limits and without, is classified without raising or looping to spans a caller can apply as they are", function()
  ---@type string[]
  local texts = vim.list_extend({}, texts_of_point_17)
  vim.list_extend(texts, texts_of_point_42.arrays)
  for _, written in ipairs(texts_of_point_42.strings) do
    texts[#texts + 1] = written.text
  end
  vim.list_extend(texts, texts_of_point_42.line_breaks)
  for _, text in ipairs(texts) do
    for _, is_limited in ipairs({ true, false }) do
      local lines = assert_formats_to_lines_without_line_breaks(text, is_limited and SMALL_LIMITS or nil)
      for position, line in ipairs(lines) do
        assert_spans_well_formed(line, ("%s%s, line %d, %s"):format(vim.inspect(text), is_limited and " with small limits" or "", position, vim.inspect(line)))
      end
    end
  end
end)

test("a line of plain words, `hello world`, has no spans: a word that is not a number, `true`, `false` or `null` is not dressed up as data", function()
  assert_spans("hello world", {})
end)

test("a word that is not exactly `true`, `false` or `null`, `nope`, `truthy,`, `tru`, `nul`, `nullx`, `True` or `NULL`, has no spans: a word that starts like a literal, holds one or is one in other letters is not a literal", function()
  for _, line in ipairs({ "nope", "truthy,", "tru", "nul", "nullx", "True", "NULL" }) do
    assert_spans(line, {})
  end
end)

test("a word that is not a number as JSON writes one, `1e`, `-`, `1.`, `.5`, `+1`, `1x`, `0x10`, `NaN` or `Infinity`, has no spans: an exponent or a fraction with no digits, a minus alone, a plus sign, a letter after the digits, a hexadecimal number, NaN and Infinity are not numbers", function()
  for _, line in ipairs({ "1e", "-", "1.", ".5", "+1", "1x", "0x10", "NaN", "Infinity" }) do
    assert_spans(line, {})
  end
end)

test("a colon alone, `:`, and a comma alone, `,`, have no spans: punctuation where a value would start is not a word", function()
  for _, line in ipairs({ ":", "," }) do
    assert_spans(line, {})
  end
end)

test('a member line whose value is a word that is not a literal, `  "a": tru`, has exactly one span, key 2–5: the key keeps its span, and the word gets none', function()
  assert_spans('  "a": tru', { { start_column = 2, end_column = 5, kind = "key" } })
end)

test('classifying a member line whose value is a word of a megabyte, a number of 1,048,576 digits or a word of 1,048,576 letters starting with `true`, gives its spans and allocates at most 64 KB more than classifying `  "n": 42,`: the word is checked where it lies in the line, and no piece of the line is copied', function()
  ---@type { name: string, line: string, expected_spans: JsonSpan[] }[]
  local long_lines = {
    {
      name = "the member line whose value is a number of 1,048,576 digits",
      line = '  "n": ' .. ("1"):rep(1024 * 1024) .. ",",
      expected_spans = { { start_column = 2, end_column = 5, kind = "key" }, { start_column = 7, end_column = 1048583, kind = "number" } },
    },
    {
      name = "the member line whose value is a word of 1,048,576 letters starting with true",
      line = '  "w": true' .. ("x"):rep(1024 * 1024 - 4) .. ",",
      expected_spans = { { start_column = 2, end_column = 5, kind = "key" } },
    },
  }
  for _, long_line in ipairs(long_lines) do
    assert_deep_eq(json_formatter.spans(long_line.line), long_line.expected_spans, long_line.name .. ", spans:")
  end
  assert_long_lines_classified_without_copying('  "n": 42,', long_lines)
end)

--- Asserts that `spans_of_line`, the classification of a copy of the
--- formatter loaded by path, gives every line of `record_of_every_span_kind`,
--- formatted with the small limits by the spec's own copy into the 18
--- expected lines, the spans written out here for it and the spans the
--- spec's own copy gives it, as plain data: a list with no metatable of
--- tables with no metatable, each holding exactly two numbers, its start and
--- end columns, and a string, its kind, one the formatter lists. Between
--- them the lines must return a span of every kind the formatter lists
--- (point 71). Classifying a line must not raise. A failure starts with
--- `environment_name` and names the line, or the kind, or how many lines
--- the record gives when they are not 18.
---@param spans_of_line fun(line: string): JsonSpan[] the classification of the copy loaded by path
---@param environment_name string names the environment in a failure, e.g. "without the editor's global"
local function assert_classifies_as_the_spec_copy_does(spans_of_line, environment_name)
  ---@type { line: string, spans: JsonSpan[] }[]
  local expected_lines_with_their_spans = {
    { line = "{", spans = {} },
    {
      line = '  "0123456789": "0123456789",  … 6 more characters  … 3 more characters',
      spans = {
        { start_column = 2, end_column = 14, kind = "key" },
        { start_column = 16, end_column = 28, kind = "string" },
        { start_column = 31, end_column = 52, kind = "trimmed" },
        { start_column = 54, end_column = 75, kind = "trimmed" },
      },
    },
    {
      line = '  "t": "0123456789",  … 3 more characters',
      spans = {
        { start_column = 2, end_column = 5, kind = "key" },
        { start_column = 7, end_column = 19, kind = "string" },
        { start_column = 22, end_column = 43, kind = "trimmed" },
      },
    },
    { line = '  "n": -1.5e+10,', spans = { { start_column = 2, end_column = 5, kind = "key" }, { start_column = 7, end_column = 15, kind = "number" } } },
    { line = '  "b": true,', spans = { { start_column = 2, end_column = 5, kind = "key" }, { start_column = 7, end_column = 11, kind = "literal" } } },
    { line = '  "z": null,', spans = { { start_column = 2, end_column = 5, kind = "key" }, { start_column = 7, end_column = 11, kind = "literal" } } },
    { line = '  "list": [', spans = { { start_column = 2, end_column = 8, kind = "key" } } },
    { line = "    1,", spans = { { start_column = 4, end_column = 5, kind = "number" } } },
    { line = '    "two",', spans = { { start_column = 4, end_column = 9, kind = "string" } } },
    { line = "    3,", spans = { { start_column = 4, end_column = 5, kind = "number" } } },
    { line = "    … 2 more items", spans = { { start_column = 4, end_column = 20, kind = "trimmed" } } },
    { line = "  ],", spans = {} },
    { line = '  "o": {', spans = { { start_column = 2, end_column = 5, kind = "key" } } },
    { line = '    "k": "v"', spans = { { start_column = 4, end_column = 7, kind = "key" }, { start_column = 9, end_column = 12, kind = "string" } } },
    { line = "  },", spans = {} },
    { line = '  "e": [],', spans = { { start_column = 2, end_column = 5, kind = "key" } } },
    { line = '  "s": "short"', spans = { { start_column = 2, end_column = 5, kind = "key" }, { start_column = 7, end_column = 14, kind = "string" } } },
    { line = "}", spans = {} },
  }
  local lines = json_formatter.format(record_of_every_span_kind, SMALL_LIMITS)
  assert_eq(#lines, #expected_lines_with_their_spans, environment_name .. ", how many lines the record gives with small limits:")
  ---@type table<string, boolean>
  local is_kind_returned = {}
  for position, expected_line in ipairs(expected_lines_with_their_spans) do
    local line = lines[position]
    local label = ("%s, line %d, %s"):format(environment_name, position, vim.inspect(line))
    assert_eq(line, expected_line.line, label .. ", its text:")
    local is_classified, spans = pcall(spans_of_line, line)
    assert_eq(is_classified, true, label .. ", classified without raising: " .. tostring(spans))
    assert_eq(type(spans), "table", label .. ", the type of its spans:")
    assert_nil(getmetatable(spans), label .. ", the metatable of its list of spans")
    assert_eq(vim.islist(spans), true, label .. ", its spans are a list: " .. vim.inspect(spans))
    for span_position, span in ipairs(spans) do
      local span_label = ("%s, span %d"):format(label, span_position)
      assert_eq(type(span), "table", span_label .. ", its type:")
      assert_nil(getmetatable(span), span_label .. ", its metatable")
      local field_count = 0
      for _ in pairs(span) do
        field_count = field_count + 1
      end
      assert_eq(field_count, 3, span_label .. ", how many fields it holds: " .. vim.inspect(span))
      assert_eq(type(span.start_column), "number", span_label .. ", the type of its start column:")
      assert_eq(type(span.end_column), "number", span_label .. ", the type of its end column:")
      assert_eq(type(span.kind), "string", span_label .. ", the type of its kind:")
      assert_eq(vim.list_contains(json_formatter.TOKEN_KINDS, span.kind), true, span_label .. ", its kind " .. vim.inspect(span.kind) .. " is one the formatter lists:")
      is_kind_returned[span.kind] = true
    end
    assert_deep_eq(spans, expected_line.spans, label .. ", its spans:")
    assert_deep_eq(spans, spans_of_listed_kinds(line), label .. ", its spans against the spec's own copy's:")
  end
  for _, kind in ipairs(json_formatter.TOKEN_KINDS) do
    assert_eq(is_kind_returned[kind], true, ("%s, a span of kind %s in the lines:"):format(environment_name, kind))
  end
end

test("the formatter loaded by path where the editor's global is absent classifies every line of a record formatted with the small limits to the expected spans, the spans the spec's own copy gives it, as plain data, a span of every kind among them", function()
  local environment = copy_of_globals()
  environment.vim = nil
  ---@module "andrew.jsonl.json_formatter"
  local formatter = setfenv(assert(loadfile(json_formatter_path)), environment)()
  assert_classifies_as_the_spec_copy_does(formatter.spans, "without the editor's global")
end)

test("the formatter loaded by path where require can load no module classifies every line of a record formatted with the small limits to the expected spans, the spans the spec's own copy gives it, as plain data, a span of every kind among them", function()
  local environment = copy_of_globals()
  ---@param module_name string
  environment.require = function(module_name)
    error("the formatter requires " .. module_name)
  end
  ---@module "andrew.jsonl.json_formatter"
  local formatter = setfenv(assert(loadfile(json_formatter_path)), environment)()
  assert_classifies_as_the_spec_copy_does(formatter.spans, "without a module loader")
end)

--- The varied set the checks over formatted lines classify (points 72 to
--- 75): point 38's records, `varied_records_with_ellipses`, and the two
--- shapes they lack, a cut key before a number (point 25) and a cut string
--- that is the last item a cut array shows (point 24).
---@type string[]
local varied_records_to_classify = vim.list_extend({}, varied_records_with_ellipses)
vim.list_extend(varied_records_to_classify, { '{"0123456789abcdef":1,"b":2}', '["a","b","0123456789abcdef","d","e"]' })

--- Formats every record of `varied_records_to_classify` with the small
--- limits and without limits, and calls `check` with each line the formatter
--- returns and a label naming the record, whether the small limits were
--- given, and the line's number and text (points 72 to 75).
---@param check fun(line: string, label: string)
local function for_each_line_of_the_varied_set(check)
  for _, text in ipairs(varied_records_to_classify) do
    for _, is_limited in ipairs({ true, false }) do
      local record_label = vim.inspect(text) .. (is_limited and " with small limits" or " without limits")
      for position, line in ipairs((json_formatter.format(text, is_limited and SMALL_LIMITS or nil))) do
        check(line, ("%s, line %d, %s"):format(record_label, position, vim.inspect(line)))
      end
    end
  end
end

test("the varied set, formatted with the small limits, holds a cut string as a member's value, as an item and as the last item a cut array shows, a cut array, a cut key before a number, before an opening bracket and before a cut string, and strings holding `…`, colons, escaped quotes and brackets", function()
  ---@type { shape: string, lines: string[] }[]
  local shapes = {
    { shape = "a cut string as a member's value, holding brackets, braces and a colon", lines = { '  "s": "a{b}[c],d:",  … 1 more character' } },
    { shape = "a cut string as an item", lines = { '    "0123456789",  … 1 more character' } },
    {
      shape = "a cut string that is the last item a cut array shows, then the cut array's marker line",
      lines = { '  "0123456789",  … 6 more characters', "  … 2 more items" },
    },
    { shape = "a cut key before a number", lines = { '  "0123456789": 1,  … 6 more characters' } },
    { shape = "a cut key before an opening bracket", lines = { '  "0123456789": [  … 6 more characters' } },
    {
      shape = "a cut key before a cut string, both holding `…`, with a marker for each",
      lines = { '  "0123…45678": "x…01234567"  … 4 more characters  … 3 more characters' },
    },
    {
      shape = "a key holding braces and a colon before a cut string holding escaped quotes and a comma",
      lines = { '  "{k:v}": "\\"q\\", and"  … 3 more characters' },
    },
    { shape = "a string holding `…` between escaped quotes", lines = { '  "\\"…\\"",' } },
  }
  ---@type string[][]
  local lines_of_records = {}
  for _, text in ipairs(varied_records_to_classify) do
    lines_of_records[#lines_of_records + 1] = json_formatter.format(text, SMALL_LIMITS)
  end
  for _, shape in ipairs(shapes) do
    local is_found = false
    for _, lines in ipairs(lines_of_records) do
      for first = 1, #lines - #shape.lines + 1 do
        local is_match = true
        for offset, expected_line in ipairs(shape.lines) do
          is_match = is_match and lines[first + offset - 1] == expected_line
        end
        is_found = is_found or is_match
      end
    end
    assert_eq(is_found, true, ("%s, the lines %s in a record of the varied set with small limits:"):format(shape.shape, vim.inspect(shape.lines)))
  end
end)

test("on every line of the varied set, formatted with the small limits and without limits, each span starts at 0 or later, ends after it starts and at or before the line's byte length, and starts at or after the end of the span before it", function()
  for_each_line_of_the_varied_set(assert_spans_well_formed)
end)

test("on every line of the varied set, formatted with the small limits and without limits, there is at most one key span, then at most one span that is a string, a number or a literal, then at most two trimmed spans, so no line has more than four spans", function()
  --- Where a span of each kind stands on a line: the key first, then the
  --- value, then the markers.
  ---@type table<JsonTokenKind, integer>
  local place_of_kind = { key = 1, string = 2, number = 2, literal = 2, trimmed = 3 }
  ---@param line string
  ---@param label string
  for_each_line_of_the_varied_set(function(line, label)
    ---@type integer[]
    local spans_in_place = { 0, 0, 0 }
    local previous_place = 1
    for position, span in ipairs(spans_of_listed_kinds(line)) do
      local place = place_of_kind[span.kind]
      assert_eq(place ~= nil, true, ("%s, span %d, its kind %s, a place on the line in this case:"):format(label, position, vim.inspect(span.kind)))
      assert_eq(place >= previous_place, true, ("%s, span %d, %s %d–%d, is of a kind that does not go before the kind of the span before it:"):format(label, position, span.kind, span.start_column, span.end_column))
      spans_in_place[place] = spans_in_place[place] + 1
      previous_place = place
    end
    assert_eq(spans_in_place[1] <= 1, true, ("%s, %d key spans, at most one:"):format(label, spans_in_place[1]))
    assert_eq(spans_in_place[2] <= 1, true, ("%s, %d spans that are a string, a number or a literal, at most one:"):format(label, spans_in_place[2]))
    assert_eq(spans_in_place[3] <= 2, true, ("%s, %d trimmed spans, at most two:"):format(label, spans_in_place[3]))
  end)
end)

test("on every line of the varied set, formatted with the small limits and without limits, each `…` outside a string is the first bytes of a trimmed span, each trimmed span begins with `…`, and the line has as many trimmed spans as `…` outside strings", function()
  local ellipses_found = 0
  ---@param line string
  ---@param label string
  for_each_line_of_the_varied_set(function(line, label)
    local trimmed_spans = spans_of_kind(line, "trimmed")
    local ellipsis_positions = ellipses_outside_strings(line)
    for _, ellipsis_at in ipairs(ellipsis_positions) do
      ellipses_found = ellipses_found + 1
      local is_start_of_a_trimmed_span = false
      for _, span in ipairs(trimmed_spans) do
        is_start_of_a_trimmed_span = is_start_of_a_trimmed_span or span.start_column == ellipsis_at - 1
      end
      assert_eq(is_start_of_a_trimmed_span, true, ("%s, the `…` outside a string at column %d is the first bytes of a trimmed span:"):format(label, ellipsis_at - 1))
    end
    for position, span in ipairs(trimmed_spans) do
      assert_eq(line:sub(span.start_column + 1, span.start_column + #"…"), "…", ("%s, trimmed span %d, %d–%d, its first bytes:"):format(label, position, span.start_column, span.end_column))
    end
    assert_eq(#trimmed_spans, #ellipsis_positions, label .. ", trimmed spans against the `…` outside strings:")
  end)
  assert_eq(ellipses_found > 0, true, "the varied set, formatted with the small limits and without limits, has `…` outside strings:")
end)

test("on every line of the varied set, formatted with the small limits and without limits, no `…` inside a string or a key is in a trimmed span", function()
  local ellipses_found = 0
  ---@param line string
  ---@param label string
  for_each_line_of_the_varied_set(function(line, label)
    local trimmed_spans = spans_of_kind(line, "trimmed")
    local ellipsis_positions = ellipses_outside_strings(line)
    local search_from = 1
    while true do
      local ellipsis_at = line:find("…", search_from, true)
      if not ellipsis_at then
        break
      end
      if not vim.list_contains(ellipsis_positions, ellipsis_at) then
        ellipses_found = ellipses_found + 1
        for position, span in ipairs(trimmed_spans) do
          assert_eq(span.end_column <= ellipsis_at - 1 or span.start_column >= ellipsis_at - 1 + #"…", true, ("%s, trimmed span %d, %d–%d, ends at or before the `…` inside a string at column %d, or starts after it:"):format(label, position, span.start_column, span.end_column, ellipsis_at - 1))
        end
      end
      search_from = ellipsis_at + #"…"
    end
  end)
  assert_eq(ellipses_found > 0, true, "the varied set has `…` inside strings:")
end)

test("each record of the varied set, formatted with the small limits, has as many trimmed spans in its lines as the trimmed places it reports", function()
  local all_trimmed_places = 0
  for _, text in ipairs(varied_records_to_classify) do
    local lines, trimmed_places = json_formatter.format(text, SMALL_LIMITS)
    local trimmed_spans = 0
    for _, line in ipairs(lines) do
      trimmed_spans = trimmed_spans + #spans_of_kind(line, "trimmed")
    end
    assert_eq(trimmed_spans, trimmed_places, vim.inspect(text) .. " with small limits, trimmed spans in its lines against the trimmed places:")
    all_trimmed_places = all_trimmed_places + trimmed_places
  end
  assert_eq(all_trimmed_places > 0, true, "the varied set has trimmed places with small limits:")
end)

test("without limits, no line of the varied set has a trimmed span", function()
  for _, text in ipairs(varied_records_to_classify) do
    for position, line in ipairs((json_formatter.format(text))) do
      assert_deep_eq(spans_of_kind(line, "trimmed"), {}, ("%s without limits, line %d, %s, its trimmed spans:"):format(vim.inspect(text), position, vim.inspect(line)))
    end
  end
end)

test("on every line of the varied set, formatted with the small limits and without limits, every byte in no span is a space, a bracket, a brace, a comma or a colon, so no token is missed and no span stops short of its token's end", function()
  ---@param line string
  ---@param label string
  for_each_line_of_the_varied_set(function(line, label)
    local spans = spans_of_listed_kinds(line)
    for column = 0, #line - 1 do
      local is_in_a_span = false
      for _, span in ipairs(spans) do
        is_in_a_span = is_in_a_span or (span.start_column <= column and column < span.end_column)
      end
      if not is_in_a_span then
        local byte = line:sub(column + 1, column + 1)
        assert_eq(byte:find("^[ %[%]{},:]$") ~= nil, true, ("%s, the byte %d at column %d, in no span, is a space, a bracket, a brace, a comma or a colon:"):format(label, line:byte(column + 1), column))
      end
    end
  end)
end)

test("on every line of the varied set, formatted with the small limits and without limits, no span begins or ends with a space", function()
  ---@param line string
  ---@param label string
  for_each_line_of_the_varied_set(function(line, label)
    for position, span in ipairs(spans_of_listed_kinds(line)) do
      local span_label = ("%s, span %d, %s %d–%d,"):format(label, position, span.kind, span.start_column, span.end_column)
      assert_eq(line:sub(span.start_column + 1, span.start_column + 1) == " ", false, span_label .. " begins with a space:")
      assert_eq(line:sub(span.end_column, span.end_column) == " ", false, span_label .. " ends with a space:")
    end
  end)
end)

test("on every line of the varied set, formatted with the small limits and without limits, a line holding only brackets, braces and a comma has no spans, and every other line has at least one", function()
  local lines_of_only_brackets, other_lines = 0, 0
  ---@param line string
  ---@param label string
  for_each_line_of_the_varied_set(function(line, label)
    local spans = spans_of_listed_kinds(line)
    if line:find("^ *[%[%]{},]+$") then
      lines_of_only_brackets = lines_of_only_brackets + 1
      assert_deep_eq(spans, {}, label .. ", a line holding only brackets, braces and a comma, its spans:")
    else
      other_lines = other_lines + 1
      assert_eq(#spans > 0, true, label .. ", a line holding more than brackets, braces and a comma, has at least one span:")
    end
  end)
  assert_eq(lines_of_only_brackets > 0, true, "the varied set has lines holding only brackets, braces and a comma:")
  assert_eq(other_lines > 0, true, "the varied set has lines holding more than brackets, braces and a comma:")
end)

test("on every line of the varied set, formatted with the small limits and without limits, the text of every key span and every string span starts with a quote and ends with the first quote after it that is not part of an escape", function()
  local keys_checked, strings_checked = 0, 0
  ---@param line string
  ---@param label string
  for_each_line_of_the_varied_set(function(line, label)
    for position, span in ipairs(spans_of_listed_kinds(line)) do
      if span.kind == "key" or span.kind == "string" then
        keys_checked = keys_checked + (span.kind == "key" and 1 or 0)
        strings_checked = strings_checked + (span.kind == "string" and 1 or 0)
        local span_label = ("%s, span %d, %s %d–%d,"):format(label, position, span.kind, span.start_column, span.end_column)
        assert_eq(line:sub(span.start_column + 1, span.start_column + 1), '"', span_label .. " its first byte:")
        local closing_quote_at = closing_quote_of_string(line, span.start_column + 1)
        assert_eq(span.end_column, closing_quote_at, span_label .. " its end column, just after the first quote after its opening one that is not part of an escape:")
      end
    end
  end)
  assert_eq(keys_checked > 0 and strings_checked > 0, true, ("the varied set has key spans and string spans: %d and %d:"):format(keys_checked, strings_checked))
end)

test("on every line of the varied set, formatted with the small limits and without limits, the byte after every key span is a colon and the byte after every string span is not", function()
  local keys_checked, strings_checked = 0, 0
  ---@param line string
  ---@param label string
  for_each_line_of_the_varied_set(function(line, label)
    for position, span in ipairs(spans_of_listed_kinds(line)) do
      if span.kind == "key" or span.kind == "string" then
        keys_checked = keys_checked + (span.kind == "key" and 1 or 0)
        strings_checked = strings_checked + (span.kind == "string" and 1 or 0)
        local byte_after = line:sub(span.end_column + 1, span.end_column + 1)
        assert_eq(byte_after == ":", span.kind == "key", ("%s, span %d, %s %d–%d, the byte after it, %s, is a colon exactly when the span is a key:"):format(label, position, span.kind, span.start_column, span.end_column, vim.inspect(byte_after)))
      end
    end
  end)
  assert_eq(keys_checked > 0 and strings_checked > 0, true, ("the varied set has key spans and string spans: %d and %d:"):format(keys_checked, strings_checked))
end)

test("on every line of the varied set, formatted with the small limits and without limits, the text of every number span is a number the built-in JSON decoder accepts", function()
  local numbers_checked = 0
  ---@param line string
  ---@param label string
  for_each_line_of_the_varied_set(function(line, label)
    for position, span in ipairs(spans_of_kind(line, "number")) do
      numbers_checked = numbers_checked + 1
      local text = line:sub(span.start_column + 1, span.end_column)
      local is_decoded, value = pcall(vim.json.decode, text)
      assert_eq(is_decoded and type(value) == "number", true, ("%s, number span %d, %d–%d, its text %s decodes to a number, not %s:"):format(label, position, span.start_column, span.end_column, vim.inspect(text), vim.inspect(value)))
    end
  end)
  assert_eq(numbers_checked > 0, true, "the varied set has number spans:")
end)

test("on every line of the varied set, formatted with the small limits and without limits, the text of every literal span is exactly true, false or null", function()
  ---@type table<string, integer>
  local literals_seen = { ["true"] = 0, ["false"] = 0, ["null"] = 0 }
  ---@param line string
  ---@param label string
  for_each_line_of_the_varied_set(function(line, label)
    for position, span in ipairs(spans_of_kind(line, "literal")) do
      local text = line:sub(span.start_column + 1, span.end_column)
      assert_eq(literals_seen[text] ~= nil, true, ("%s, literal span %d, %d–%d, its text %s is true, false or null:"):format(label, position, span.start_column, span.end_column, vim.inspect(text)))
      literals_seen[text] = literals_seen[text] + 1
    end
  end)
  for _, word in ipairs({ "true", "false", "null" }) do
    assert_eq(literals_seen[word] > 0, true, ("the varied set has a literal span holding %s:"):format(word))
  end
end)

test("on every line of the varied set, formatted with the small limits and without limits, the text of every trimmed span is `…`, one space, a count, and ` more item`, ` more items`, ` more character` or ` more characters`", function()
  ---@type table<string, integer>
  local units_seen = { item = 0, items = 0, character = 0, characters = 0 }
  ---@param line string
  ---@param label string
  for_each_line_of_the_varied_set(function(line, label)
    for position, span in ipairs(spans_of_kind(line, "trimmed")) do
      local text = line:sub(span.start_column + 1, span.end_column)
      local count, unit = text:match("^… (%d[%d,]*) more (%a+)$")
      assert_eq(count ~= nil and units_seen[unit] ~= nil, true, ("%s, trimmed span %d, %d–%d, its text %s is `…`, one space, a count, and ` more item`, ` more items`, ` more character` or ` more characters`:"):format(label, position, span.start_column, span.end_column, vim.inspect(text)))
      units_seen[unit] = units_seen[unit] + 1
    end
  end)
  for _, unit in ipairs({ "item", "items", "character", "characters" }) do
    assert_eq(units_seen[unit] > 0, true, ("the varied set has a trimmed span ending in ` more %s`:"):format(unit))
  end
end)

test("the key spans of nested records of the varied set, formatted without limits, hold each record's keys as written, in the order the record has them, at every depth", function()
  -- The keys are listed by hand: decoding a record loses their order.
  ---@type { text: string, keys: string[] }[]
  local records = {
    { text = '{"a":[{"b":{"c":[[{"d":{"e":[1,{"f":"ten levels deep"}]}}]]}}]}', keys = { '"a"', '"b"', '"c"', '"d"', '"e"', '"f"' } },
    { text = '{"integers":[0,42,-7,12345678901234567890],"decimals":[18.40,-0.5,3.14],"exponents":[1.2e-3,1E+2,-6.02E23],"minus zero":-0}', keys = { '"integers"', '"decimals"', '"exponents"', '"minus zero"' } },
    { text = '{"é ü ñ":"✓ 漢字 😀","emoji":["😀","\\ud83d\\ude00"],"escaped":"\\u00e9\\n\\t\\/\\b\\f\\r"}', keys = { '"é ü ñ"', '"emoji"', '"escaped"' } },
    { text = unevenly_spaced_record, keys = { '"a"', '"b"', '"c"', '"d"' } },
  }
  for _, record in ipairs(records) do
    assert_eq(vim.list_contains(varied_records_to_classify, record.text), true, vim.inspect(record.text) .. " is a record of the varied set:")
    ---@type string[]
    local key_texts = {}
    for _, line in ipairs((json_formatter.format(record.text))) do
      for _, span in ipairs(spans_of_kind(line, "key")) do
        key_texts[#key_texts + 1] = line:sub(span.start_column + 1, span.end_column)
      end
    end
    assert_deep_eq(key_texts, record.keys, vim.inspect(record.text) .. " without limits, the texts of its key spans, in order:")
  end
end)

test("classifying lines leaves the formatter's kinds holding the same five names, in the same order, they held when the spec loaded the formatter", function()
  assert_deep_eq(json_formatter.TOKEN_KINDS, token_kinds_as_loaded, "the formatter's kinds after the span cases before this one:")
  for _, line in ipairs({ '  "t": "0123456789",  … 3 more characters', '  "n": 42', '  "b": true,', "  … 2 more items", "}", "" }) do
    json_formatter.spans(line)
    assert_deep_eq(json_formatter.TOKEN_KINDS, token_kinds_as_loaded, vim.inspect(line) .. ", the formatter's kinds after classifying it:")
  end
end)

_H.finish()
