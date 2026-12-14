-- Spec for lua/andrew/fortran/lsp_stdio.lua -- the fortran-extras server
-- hosted over stdin and stdout, for an editor that is not Neovim -- and for
-- its launcher, scripts/fortran-extras-stdio.lua.
--
-- WHAT IT PINS
--
-- In-process, the server reads Neovim's own buffers and Neovim's client list.
-- Out of process neither exists: the text is in the editor, and so is fortls.
-- The host replaces both, and each replacement fails silently when it breaks
-- -- a hover that answers for the wrong text still answers:
--
--   1. The mirror. Providers must read the text the editor SENT, including
--      text it has not saved, and stop reading it once the editor closes the
--      document.
--   2. Incremental sync. The server's own `change = 0` is right inside Neovim
--      and would starve the mirror here: the editor would send didOpen and
--      never a didChange. Each edit's range is applied in the editor's column
--      unit, and the mirror keeps no undo history.
--   3. The fortls flag. Hover leaves intrinsics to fortls when fortls is
--      there; here only the editor knows whether it is.
--   4. The write event. The project caches are dropped on BufWritePost, which
--      nothing in this process fires by itself.
--   5. The wire. Messages arrive split at arbitrary bytes, and the process
--      must end when the editor says so or goes away.
--   6. Versions and positions. Each publish carries the version the editor
--      last sent, and an editor that offers no utf-8 gets UTF-16 columns.
--
-- Discriminating power (each verified by reintroducing the bug):
--   * "a message split across reads decodes once" fails if the decoder parses
--     each read by itself instead of keeping the unfinished bytes.
--   * "two messages in one read both decode" fails if the decoder stops after
--     the first body.
--   * "the length counts bytes" fails if the header is computed from anything
--     but the encoded body's byte length.
--   * "a JSON null arrives as an absent field" fails if the `luanil` option is
--     dropped: `params` is then vim.NIL, a userdata, and the first handler to
--     index it throws.
--   * "a header split byte by byte decodes" fails if the decoder looks for a
--     header only in the input it has joined, not in the chunks after it.
--   * "initialize asks for each change's ranges" fails if the host stops
--     overriding `change`, and also if it does so by editing
--     lsp.capabilities() itself, which would turn sync on inside Neovim.
--   * "random range edits keep the mirror equal to the editor's text" fails
--     if a range is applied in UTF-16 units as bytes (or the reverse), if
--     the changes of one didChange are not applied in order, if an edit
--     reaching the document's empty last line is refused or lands a line
--     early, or if a final newline added or removed by an edit leaves the
--     buffer with an extra empty line.
--   * "the mirror keeps no undo history" fails if the mirror buffer keeps the
--     global 'undolevels': every edit would be held for the process's life.
--   * "a request that fails outside its handler is answered" fails if the host
--     lets the error escape without replying InternalError.
--   * "hover reads the text the editor sent, not the file" fails if didOpen
--     stops filling the mirror, or fills it from disk.
--   * "a change replaces the mirrored text" fails if didChange is not applied.
--   * "a final newline does not add a line" fails if the trailing empty piece
--     of the split is kept: every document would end in a line the file does
--     not have.
--   * "the editor's word on fortls silences the intrinsics" fails if the
--     initializationOptions are not passed to lsp.declare_fortls, or if
--     lsp_hover goes back to asking the client list directly.
--   * "the editor's naming convention reaches the diagnostics" fails if
--     initialize stops handing its options to lsp_diagnostics.configure: there
--     is no vim.g in this process, so the naming rules would never run.
--   * "didSave fires BufWritePost for the document" fails if the event is not
--     fired, or is fired without the mirror buffer's name to match on.
--   * "a closed document is forgotten" fails if didClose leaves the buffer.
--   * "diagnostics carry the version the editor last sent" fails if didOpen
--     or didChange is not recorded, or the publish is not stamped.
--   * "an editor that offers utf-8 gets bytes, any other UTF-16" fails if the
--     host ignores the offered encodings.
--   * "a UTF-16 editor's request and answer columns are recoded" and "... its
--     diagnostic columns are recoded" fail if either direction is not
--     recoded, or if the utf-8 editor's columns are recoded too.
--   * "a didChange with a JSON null change applies none and keeps its
--     version" fails if an array's null decodes to nil: `[change, null]`
--     then applies its change and `[null, change]` records the version.
--   * "a utf-8 column inside a character edits after it" fails if a column
--     is used as a byte offset unchecked: the edit splits the character.
--   * "a column is recoded as vim.str_utfindex and vim.str_byteindex count
--     it" fails if the host's own column map counts any character, or a
--     column inside one or past the line, differently from Neovim.
--   * "a long line's hints are recoded in time linear in the line" fails if
--     each Position re-reads and re-scans its line: 1.8 s over the utf-8
--     answer, against a 150 ms bound.
--   * "a publish on ASCII lines goes out as the analysis' own list" fails if
--     every publish is copied for recoding, whether a column changes or not.
--   * "a publish is recoded against the text of its version" fails if the
--     columns are recoded against the mirror's newer text: 31, not 25.
--   * "exit follows the protocol's exit code" fails if the shutdown request is
--     not remembered.
--   * "the launcher serves a real pipe and ends with it" fails if serve()
--     returns (nvim -l then exits at once), or if anything but frames reaches
--     stdout.
--   * "a closed stdin ends the process" fails if end of input is not noticed:
--     the server would outlive its editor.
--
-- Run with: nvim --headless -u NONE -l tests/fortran_lsp_stdio_spec.lua

---@type SpecHelper
local _H =
  dofile((debug.getinfo(1, "S").source:gsub("^@", "")):match("^(.*)[/\\]") .. "/spec_helper.lua")
local test, assert_eq, assert_true = _H.test, _H.assert_eq, _H.assert_true
local assert_nil, assert_match, assert_deep_eq = _H.assert_nil, _H.assert_match, _H.assert_deep_eq

package.path = vim.fn.stdpath("config") .. "/lua/?.lua;" .. package.path

local stdio = require("andrew.fortran.lsp_stdio")
local lsp = require("andrew.fortran.lsp")
local nvim_compat = require("andrew.utils.nvim_compat")

local LAUNCHER = vim.fn.stdpath("config") .. "/scripts/fortran-extras-stdio.lua"

-- Helpers -------------------------------------------------------------------

--- One hosted server and everything it said.
---@class FortranLspStdioSpecClient
---@field receive fun(message: table)
---@field sent table[]
---@field exit_codes integer[]

---@return FortranLspStdioSpecClient
local function new_client()
  local sent = {} ---@type table[]
  local exit_codes = {} ---@type integer[]
  local receive = stdio.host(
    ---@param message table
    function(message)
      sent[#sent + 1] = message
    end,
    ---@param code integer
    function(code)
      exit_codes[#exit_codes + 1] = code
    end
  )
  return { receive = receive, sent = sent, exit_codes = exit_codes }
end

--- An editor that offers utf-8, as Helix does. Offering none means UTF-16.
local UTF8_EDITOR = { general = { positionEncodings = { "utf-8", "utf-32", "utf-16" } } }

local next_id = 0

--- Send one request and wait for its reply (replies are scheduled).
---@param client FortranLspStdioSpecClient
---@param method string
---@param params table|nil
---@return table reply the whole reply message
local function request(client, method, params)
  next_id = next_id + 1
  local id = next_id
  client.receive({ jsonrpc = "2.0", id = id, method = method, params = params })
  local reply ---@type table|nil
  assert_true(
    vim.wait(10000, function()
      for _, message in ipairs(client.sent) do
        if message.id == id then
          reply = message
          return true
        end
      end
      return false
    end, 10),
    method .. " was answered:"
  )
  ---@cast reply -nil
  return reply
end

---@param client FortranLspStdioSpecClient
---@param method string
---@param params table|nil
local function notify(client, method, params)
  client.receive({ jsonrpc = "2.0", method = method, params = params })
end

--- A client that has said `initialize`.
---@param options table|nil the initializationOptions
---@return FortranLspStdioSpecClient
local function initialized_client(options)
  local client = new_client()
  request(client, "initialize", { capabilities = {}, initializationOptions = options })
  return client
end

--- The URI of a path inside a fresh, empty project (a `.git` marker, so the
--- project scan stays in the temp directory and out of this repository).
---@param name string
---@return string uri, string path
local function project_document(name)
  local dir = vim.fn.tempname()
  vim.fn.mkdir(dir .. "/.git", "p")
  local path = dir .. "/" .. name
  return nvim_compat.uri_from_file_name(path), path
end

---@param client FortranLspStdioSpecClient
---@param uri string
---@param text string
local function open(client, uri, text)
  notify(client, "textDocument/didOpen", {
    textDocument = { uri = uri, languageId = "fortran", version = 1, text = text },
  })
end

--- The hover text at the first occurrence of `word` on line `lnum` of `text`,
--- nil when the server answers null.
---@param client FortranLspStdioSpecClient
---@param uri string
---@param text string
---@param lnum integer 1-based
---@param word string
---@return string|nil
local function hover_text(client, uri, text, lnum, word)
  local line = vim.split(text, "\n", { plain = true })[lnum]
  local col = assert(line:find(word, 1, true), word .. " is on line " .. lnum)
  local reply = request(client, "textDocument/hover", {
    textDocument = { uri = uri },
    position = lsp.to_pos(lnum, col),
  })
  if reply.result == vim.NIL then
    return nil
  end
  return reply.result.contents.value
end

-- Framing -------------------------------------------------------------------

test("a message split across reads decodes once", function()
  local frame = stdio.encode({ jsonrpc = "2.0", id = 7, method = "shutdown" })
  local decode = stdio.decoder()
  -- Cut inside the header, then inside the body.
  assert_eq(#decode(frame:sub(1, 9)), 0, "half a header is no message:")
  assert_eq(#decode(frame:sub(10, #frame - 5)), 0, "half a body is no message:")
  local messages = decode(frame:sub(#frame - 4))
  assert_eq(#messages, 1, "the last bytes complete it:")
  assert_eq(messages[1].id, 7)
  assert_eq(messages[1].method, "shutdown")
end)

test("two messages in one read both decode", function()
  local decode = stdio.decoder()
  local messages =
    decode(stdio.encode({ id = 1, method = "a" }) .. stdio.encode({ id = 2, method = "b" }))
  assert_eq(#messages, 2)
  assert_eq(messages[1].method, "a")
  assert_eq(messages[2].method, "b")
end)

test("the length counts bytes", function()
  -- Two-byte characters: a length counted in characters would cut the body
  -- short and leave its tail to be read as the next header.
  local frame = stdio.encode({ id = 1, method = "é", params = { text = "çà" } })
  local length, body = frame:match("^Content%-Length: (%d+)\r\n\r\n(.*)$")
  assert_eq(tonumber(length), #body, "the header is the body's byte length:")
  local messages = stdio.decoder()(frame .. stdio.encode({ id = 2, method = "next" }))
  assert_eq(#messages, 2, "and the message after it is still found:")
  assert_eq(messages[1].params.text, "çà")
end)

test("a header split byte by byte decodes", function()
  local decode = stdio.decoder()
  local stream = stdio.encode({ id = 1, method = "a" }) .. stdio.encode({ id = 2, method = "b" })
  local ids = {} ---@type integer[]
  for i = 1, #stream do
    for _, message in ipairs(decode(stream:sub(i, i))) do
      ids[#ids + 1] = message.id
    end
  end
  assert_deep_eq(ids, { 1, 2 }, "each message once, in order:")
end)

test("a JSON null arrives as an absent field", function()
  local body = '{"jsonrpc":"2.0","id":3,"method":"shutdown","params":null}'
  local messages = stdio.decoder()("Content-Length: " .. #body .. "\r\n\r\n" .. body)
  assert_eq(#messages, 1)
  assert_nil(messages[1].params, "null is nil, not vim.NIL:")
end)

-- The mirror ----------------------------------------------------------------

test("initialize asks for each change's ranges", function()
  local reply = request(new_client(), "initialize", { capabilities = {} })
  local sync = reply.result.capabilities.textDocumentSync
  assert_eq(sync.change, 2, "incremental sync over stdio:")
  assert_true(sync.openClose, "open and close are still sent:")
  assert_deep_eq(sync.save, { includeText = false }, "and save, without which Zed sends none:")
  assert_eq(lsp.capabilities().textDocumentSync.change, 0, "and still none inside Neovim:")
end)

test("hover reads the text the editor sent, not the file", function()
  local client = initialized_client(nil)
  local uri, path = project_document("unsaved.f90")
  -- The file on disk has no name to answer for on that line.
  vim.fn.writefile({ "      x = 1" }, path)
  local text = "      call MPI_Init(ierr)\n"
  open(client, uri, text)
  local value = hover_text(client, uri, text, 1, "MPI_Init")
  ---@cast value -nil
  assert_match(value, "MPI_Init", "the answer is for the editor's text:")
end)

test("a change replaces the mirrored text", function()
  local client = initialized_client(nil)
  local uri = project_document("changed.f90")
  local before = "      call MPI_Init(ierr)\n"
  open(client, uri, before)
  assert_true(
    hover_text(client, uri, before, 1, "MPI_Init") ~= nil,
    "the name is answered before the change:"
  )

  local after = "      call my_setup(ierr)\n      call MPI_Finalize(ierr)\n"
  notify(client, "textDocument/didChange", {
    textDocument = { uri = uri, version = 2 },
    contentChanges = { { text = after } },
  })
  assert_nil(hover_text(client, uri, after, 1, "my_setup"), "the old name is gone from line 1:")
  local value = hover_text(client, uri, after, 2, "MPI_Finalize")
  ---@cast value -nil
  assert_match(value, "MPI_Finalize", "and the new line 2 is there:")
end)

test("a final newline does not add a line", function()
  local client = initialized_client(nil)
  local uri, path = project_document("lines.f90")
  open(client, uri, "      x = 1\r\n      y = 2\r\n")
  local lines = vim.api.nvim_buf_get_lines(vim.fn.bufnr(path), 0, -1, false)
  assert_eq(#lines, 2, "two lines, as Neovim reads the same file:")
  assert_eq(lines[2], "      y = 2", "and no carriage return left on them:")
end)

--- The LSP Position of byte `offset` (1-based, a character boundary) of
--- `text`, its column counted in `encoding`.
---@param text string
---@param offset integer
---@param encoding "utf-8"|"utf-16"
---@return { line: integer, character: integer }
local function position_of(text, offset, encoding)
  local before = text:sub(1, offset - 1)
  local _, line = before:gsub("\n", "")
  local prefix = before:match("[^\n]*$")
  local character = encoding == "utf-8" and #prefix or vim.str_utfindex(prefix, "utf-16")
  return { line = line, character = character }
end

--- The lines and 'endofline' a buffer holding `text` has.
---@param text string
---@return string[] lines, boolean eol
local function buffer_of_text(text)
  local lines = vim.split(text, "\n", { plain = true })
  local eol = #lines > 1 and lines[#lines] == ""
  if eol then
    lines[#lines] = nil
  end
  return lines, eol
end

--- Pieces a random edit inserts: multi-byte, astral, line breaks.
local PIECES = { "", "a", "xy", " ", "\n", "é", "😀", "ß\n", "q\n\nr", "é😀\n" }

--- A random character boundary of `text`, sometimes its end.
---@param text string
---@return integer
local function random_offset(text)
  local starts = vim.str_utf_pos(text)
  local index = math.random(0, #starts + 2)
  return starts[index] or #text + 1
end

--- One random range change against `text`: the change and the text after it.
---@param text string
---@param encoding "utf-8"|"utf-16"
---@return table change, string after
local function random_change(text, encoding)
  local a, b = random_offset(text), random_offset(text)
  local first, last = math.min(a, b), math.max(a, b)
  local piece = PIECES[math.random(#PIECES)]
  local change = {
    range = {
      start = position_of(text, first, encoding),
      ["end"] = position_of(text, last, encoding),
    },
    text = piece,
  }
  return change, text:sub(1, first - 1) .. piece .. text:sub(last)
end

test("random range edits keep the mirror equal to the editor's text", function()
  local seed = 20261213
  math.randomseed(seed)
  for _, editor in ipairs({
    { capabilities = {}, encoding = "utf-16" },
    { capabilities = UTF8_EDITOR, encoding = "utf-8" },
  }) do
    local client = new_client()
    request(client, "initialize", { capabilities = editor.capabilities })
    local uri = project_document("random_" .. editor.encoding .. ".f90")
    local text = "program p\n  x = 'é😀'\nend\n"
    open(client, uri, text)
    local bufnr = assert(lsp.open_buffer(uri), "the mirror is open")
    for step = 1, 300 do
      local changes = {} ---@type table[]
      for i = 1, math.random(3) do
        changes[i], text = random_change(text, editor.encoding)
      end
      if step % 50 == 0 then
        text = "  y = 'ß'\n"
        changes[#changes + 1] = { text = text }
      end
      notify(client, "textDocument/didChange", {
        textDocument = { uri = uri, version = step + 1 },
        contentChanges = changes,
      })
      local lines, eol = buffer_of_text(text)
      local where = ("%s, seed %d, step %d:"):format(editor.encoding, seed, step)
      assert_deep_eq(vim.api.nvim_buf_get_lines(bufnr, 0, -1, true), lines, where)
      assert_eq(vim.bo[bufnr].endofline, eol, where)
    end
  end
end)

test("the mirror keeps no undo history", function()
  local client = initialized_client(nil)
  local uri = project_document("undo.f90")
  open(client, uri, "      x = 1\n")
  local at = { line = 0, character = 6 }
  notify(client, "textDocument/didChange", {
    textDocument = { uri = uri, version = 2 },
    contentChanges = { { range = { start = at, ["end"] = at }, text = "y" } },
  })
  local bufnr = assert(lsp.open_buffer(uri), "the mirror is open")
  assert_eq(vim.api.nvim_buf_get_lines(bufnr, 0, 1, true)[1], "      yx = 1", "the edit landed:")
  assert_eq(vim.fn.undotree(bufnr).seq_last, 0, "and nothing was saved to undo it:")
end)

test("a request that fails outside its handler is answered", function()
  local client = initialized_client(nil)
  local uri = project_document("malformed.f90")
  open(client, uri, "      print *, 'é'\n")
  -- A fractional line: the UTF-16 recoding reads the mirror before any
  -- handler runs, and the buffer API refuses the index.
  local ok = pcall(client.receive, {
    jsonrpc = "2.0",
    id = "bad",
    method = "textDocument/hover",
    params = { textDocument = { uri = uri }, position = { line = 0.5, character = 1 } },
  })
  assert_true(not ok, "the failure still reaches the caller to report:")
  local reply = client.sent[#client.sent]
  assert_eq(reply.id, "bad", "the request is answered:")
  assert_eq(reply.error.code, -32603, "with InternalError:")
end)

-- fortls --------------------------------------------------------------------

test("the editor's word on fortls silences the intrinsics", function()
  local text = "      n = size(a)\n"

  local alone = initialized_client(nil)
  local uri = project_document("alone.f90")
  open(alone, uri, text)
  assert_true(
    hover_text(alone, uri, text, 1, "size") ~= nil,
    "with no fortls the intrinsic is answered:"
  )

  local beside = initialized_client({ fortls = true })
  local uri_beside = project_document("beside.f90")
  open(beside, uri_beside, text)
  assert_nil(hover_text(beside, uri_beside, text, 1, "size"), "beside fortls it is fortls's:")
end)

test("the editor's naming convention reaches the diagnostics", function()
  local D = require("andrew.fortran.lsp_diagnostics")
  local naming = { module = { "_mod$" }, type = { "_t$" }, kind = { "^dp$" } }
  initialized_client({ fortls = true, naming = naming })
  assert_deep_eq(D.naming(), naming, "initializationOptions.naming is the convention:")
  initialized_client({ fortls = true })
  assert_nil(D.naming(), "an editor that sends none switches the rule off:")
end)

-- Events --------------------------------------------------------------------

test("didSave fires BufWritePost for the document", function()
  local client = initialized_client(nil)
  local uri, path = project_document("saved.f90")
  open(client, uri, "      END\n")

  local written = {} ---@type integer[]
  local autocmd = assert(vim.api.nvim_create_autocmd("BufWritePost", {
    -- A pattern, as every provider's invalidation autocmd has.
    pattern = "*.f90",
    ---@param ev vim.api.keyset.create_autocmd.callback_args
    callback = function(ev)
      written[#written + 1] = ev.buf
    end,
  }))
  notify(client, "textDocument/didSave", { textDocument = { uri = uri } })
  vim.api.nvim_del_autocmd(autocmd)

  assert_eq(#written, 1, "the event fired once:")
  assert_eq(written[1], vim.fn.bufnr(path), "for the mirror buffer:")
end)

test("a closed document is forgotten", function()
  local client = initialized_client(nil)
  local uri, path = project_document("closed.f90")
  local text = "      call MPI_Init(ierr)\n"
  open(client, uri, text)
  assert_true(hover_text(client, uri, text, 1, "MPI_Init") ~= nil, "answered while open:")

  notify(client, "textDocument/didClose", { textDocument = { uri = uri } })
  assert_eq(vim.fn.bufnr(path), -1, "the mirror buffer is wiped:")
end)

-- Versions and positions ----------------------------------------------------

--- The publishes for `uri`, once there are `count` of them.
---@param client FortranLspStdioSpecClient
---@param uri string
---@param count integer
---@return table[]
local function publishes(client, uri, count)
  local found = {} ---@type table[]
  assert_true(
    vim.wait(10000, function()
      found = vim.tbl_filter(function(message)
        return message.method == "textDocument/publishDiagnostics" and message.params.uri == uri
      end, client.sent)
      return #found >= count
    end, 10),
    count .. " publishes arrived:"
  )
  return found
end

test("diagnostics carry the version the editor last sent", function()
  local client = initialized_client(nil)
  local uri = project_document("versioned.f90")
  local text = "program versioned\nend program versioned\n"
  notify(client, "textDocument/didOpen", {
    textDocument = { uri = uri, languageId = "fortran", version = 3, text = text },
  })
  local opened = publishes(client, uri, 1)[1].params
  assert_eq(#opened.diagnostics, 0, "a clean file publishes an empty list:")
  assert_eq(opened.version, 3, "versioned, so the editor need not wait for more:")

  notify(client, "textDocument/didChange", {
    textDocument = { uri = uri, version = 4 },
    contentChanges = { { text = text } },
  })
  notify(client, "textDocument/didSave", { textDocument = { uri = uri } })
  assert_eq(publishes(client, uri, 2)[2].params.version, 4, "a save publishes the changed version:")

  notify(client, "textDocument/didClose", { textDocument = { uri = uri } })
  assert_nil(
    publishes(client, uri, 3)[3].params.version,
    "the withdrawal of a closed document has none:"
  )
end)

test("a change past the end of the document is clamped to the end", function()
  local client = initialized_client(nil)
  local uri = project_document("past_end.f90")
  open(client, uri, "      x = 1\n")
  local beyond = { line = 7, character = 3 }
  notify(client, "textDocument/didChange", {
    textDocument = { uri = uri, version = 2 },
    contentChanges = { { range = { start = beyond, ["end"] = beyond }, text = "      y = 2\n" } },
  })
  local bufnr = assert(lsp.open_buffer(uri), "the mirror is open")
  assert_deep_eq(
    vim.api.nvim_buf_get_lines(bufnr, 0, -1, true),
    { "      x = 1", "      y = 2" },
    "the text lands at the end, with no line lent and left behind:"
  )
  assert_true(vim.bo[bufnr].endofline, "and the final newline is still 'endofline':")
end)

test("a didChange with a malformed change applies none and keeps its version", function()
  local client = initialized_client(nil)
  local uri = project_document("malformed_change.f90")
  local text = "program kept\nend program kept\n"
  open(client, uri, text)
  -- The open's publish first: a save while its analysis runs supersedes it.
  publishes(client, uri, 1)
  local bufnr = assert(lsp.open_buffer(uri), "the mirror is open")
  local logged = {} ---@type string[]
  local notify_before = vim.notify
  ---@diagnostic disable-next-line: duplicate-set-field
  vim.notify = function(msg)
    logged[#logged + 1] = tostring(msg)
  end
  local at = { line = 0, character = 0 }
  for version = 2, 3 do
    -- The second change ends before it starts.
    pcall(notify, client, "textDocument/didChange", {
      textDocument = { uri = uri, version = version },
      contentChanges = {
        { range = { start = at, ["end"] = at }, text = "x" },
        { range = { start = { line = 0, character = 4 }, ["end"] = at }, text = "y" },
      },
    })
  end
  vim.notify = notify_before
  assert_deep_eq(
    vim.api.nvim_buf_get_lines(bufnr, 0, -1, true),
    { "program kept", "end program kept" },
    "not even the valid first change was applied:"
  )
  assert_eq(#logged, 1, "the malformed messages are logged once:")
  notify(client, "textDocument/didSave", { textDocument = { uri = uri } })
  assert_eq(
    publishes(client, uri, 2)[2].params.version,
    1,
    "a save publishes the version of the text the mirror holds:"
  )
end)

--- Send one JSON body through the decoder, as the wire delivers it.
---@param client FortranLspStdioSpecClient
---@param body string
local function receive_json(client, body)
  for _, message in ipairs(stdio.decoder()(("Content-Length: %d\r\n\r\n%s"):format(#body, body))) do
    client.receive(message)
  end
end

test("a didChange with a JSON null change applies none and keeps its version", function()
  local valid =
    '{"range":{"start":{"line":0,"character":0},"end":{"line":0,"character":0}},"text":"x"}'
  for _, case in ipairs({
    { name = "null last", changes = "[" .. valid .. ",null]" },
    { name = "null first", changes = "[null," .. valid .. "]" },
  }) do
    local client = initialized_client(nil)
    local uri = project_document("null_change.f90")
    local text = "program kept\nend program kept\n"
    open(client, uri, text)
    publishes(client, uri, 1)
    local bufnr = assert(lsp.open_buffer(uri), "the mirror is open")
    local notify_before = vim.notify
    ---@diagnostic disable-next-line: duplicate-set-field
    vim.notify = function() end
    receive_json(
      client,
      ('{"jsonrpc":"2.0","method":"textDocument/didChange","params":{"textDocument":{"uri":%s,"version":2},"contentChanges":%s}}'):format(
        vim.json.encode(uri),
        case.changes
      )
    )
    vim.notify = notify_before
    assert_deep_eq(
      vim.api.nvim_buf_get_lines(bufnr, 0, -1, true),
      { "program kept", "end program kept" },
      case.name .. ": no change was applied:"
    )
    notify(client, "textDocument/didSave", { textDocument = { uri = uri } })
    assert_eq(
      publishes(client, uri, 2)[2].params.version,
      1,
      case.name .. ": the version is the text's the mirror holds:"
    )
  end
end)

test("a utf-8 column inside a character edits after it", function()
  local client = new_client()
  request(client, "initialize", { capabilities = UTF8_EDITOR })
  local uri = project_document("inside_char.f90")
  open(client, uri, "      s = 'é😀'\n")
  local bufnr = assert(lsp.open_buffer(uri), "the mirror is open")
  -- Byte 12 is inside 'é' (bytes 11-12), bytes 14-15 inside '😀' (13-16).
  notify(client, "textDocument/didChange", {
    textDocument = { uri = uri, version = 2 },
    contentChanges = {
      {
        range = { start = { line = 0, character = 14 }, ["end"] = { line = 0, character = 15 } },
        text = "y",
      },
      {
        range = { start = { line = 0, character = 12 }, ["end"] = { line = 0, character = 12 } },
        text = "x",
      },
    },
  })
  local line = vim.api.nvim_buf_get_lines(bufnr, 0, 1, true)[1]
  assert_eq(line, "      s = 'éx😀y'", "each column is moved to its character's end:")
end)

test("an editor that offers utf-8 gets bytes, any other UTF-16", function()
  local bytes = request(new_client(), "initialize", { capabilities = UTF8_EDITOR })
  assert_eq(bytes.result.capabilities.positionEncoding, "utf-8", "the providers' own unit:")
  local units = request(new_client(), "initialize", { capabilities = {} })
  assert_eq(units.result.capabilities.positionEncoding, "utf-16", "no offer means UTF-16:")
end)

-- 'é' is two bytes and one UTF-16 unit, '😀' four bytes and two units.
local WIDE = "'é😀'"

test("a UTF-16 editor's request and answer columns are recoded", function()
  local text = "      print *, " .. WIDE .. "; call MPI_Init(ierr)\n"
  local line = text:sub(1, -2)
  local byte_col = assert(line:find("MPI_Init", 1, true)) - 1
  local unit_col = vim.str_utfindex(line, "utf-16", byte_col)
  for _, editor in ipairs({
    { capabilities = {}, col = unit_col, name = "UTF-16" },
    { capabilities = UTF8_EDITOR, col = byte_col, name = "utf-8" },
  }) do
    local client = new_client()
    request(client, "initialize", { capabilities = editor.capabilities })
    local uri = project_document("wide_hover.f90")
    open(client, uri, text)
    local reply = request(client, "textDocument/hover", {
      textDocument = { uri = uri },
      position = { line = 0, character = editor.col + 2 },
    })
    assert_true(
      reply.result ~= vim.NIL,
      editor.name .. ": MPI_Init is found at the editor's column:"
    )
    assert_eq(
      reply.result.range.start.character,
      editor.col,
      editor.name .. ": the range is in its columns:"
    )
  end
end)

test("a UTF-16 editor's diagnostic columns are recoded", function()
  local line = "  character(len=*), parameter :: tag = " .. WIDE .. ", mpi_tally = 'x'"
  local text = "module wide_mod\n  implicit none\n" .. line .. "\nend module wide_mod\n"
  local byte_col = assert(line:find("mpi_tally", 1, true)) - 1
  local client = initialized_client(nil)
  local uri = project_document("wide_mod.f90")
  open(client, uri, text)
  local reserved = vim.tbl_filter(function(d)
    return d.code == "mpiReservedName"
  end, publishes(client, uri, 1)[1].params.diagnostics)
  assert_eq(#reserved, 1, "the reserved name is reported:")
  assert_eq(reserved[1].range.start.line, 2)
  assert_eq(
    reserved[1].range.start.character,
    vim.str_utfindex(line, "utf-16", byte_col),
    "in UTF-16 units:"
  )
end)

test("a column is recoded as vim.str_utfindex and vim.str_byteindex count it", function()
  local seed = 20261214
  math.randomseed(seed)
  -- ASCII, two-, three- and four-byte characters, and bytes that start no
  -- well-formed one (a lone continuation, 0xFF, a lead byte before ASCII).
  local pieces = { "a", "bc", "é", "€", "😀", "\128", "\255", "\195a" }
  for _ = 1, 300 do
    local parts = {} ---@type string[]
    for i = 1, math.random(0, 12) do
      parts[i] = pieces[math.random(#pieces)]
    end
    -- At least one wide piece: an ASCII line is left as it is, even a column
    -- past its end.
    parts[#parts + 1] = pieces[math.random(3, #pieces)]
    local text = table.concat(parts)
    local units = vim.str_utfindex(text, "utf-16", #text, false)
    for col = 0, #text + 2 do
      assert_eq(
        stdio.recode_column(text, col, true),
        vim.str_utfindex(text, "utf-16", col, false),
        ("seed %d, %q byte %d:"):format(seed, text, col)
      )
    end
    for col = 0, units + 2 do
      assert_eq(
        stdio.recode_column(text, col, false),
        vim.str_byteindex(text, "utf-16", col, false),
        ("seed %d, %q unit %d:"):format(seed, text, col)
      )
    end
  end
end)

test("a long line's hints are recoded in time linear in the line", function()
  -- Two lines of 64 KiB of calls, each call with an inlay hint: one ASCII,
  -- one after a string outside ASCII, whose every hint's column is recoded.
  -- Read and scanned once per hint, the ASCII line cost the UTF-16 editor
  -- 1.1 s (16.7 s at 256 KiB).
  local calls = ("call MPI_Barrier(comm, ierr); "):rep(2184)
  local line = "  s = 'é😀'; " .. calls
  local text = "subroutine s(comm)\n  integer comm, ierr\n  character(8) s\n  "
    .. calls
    .. "\n"
    .. line
    .. "\nend subroutine s\n"
  local elapsed = {} ---@type table<string, number>
  local hints = {} ---@type table<string, table[]>
  for _, editor in ipairs({
    { capabilities = UTF8_EDITOR, name = "utf-8" },
    { capabilities = {}, name = "utf-16" },
  }) do
    local client = new_client()
    request(client, "initialize", { capabilities = editor.capabilities })
    local uri = project_document("long_line.f90")
    open(client, uri, text)
    local start = vim.uv.hrtime()
    local reply = request(client, "textDocument/inlayHint", {
      textDocument = { uri = uri },
      range = { start = { line = 0, character = 0 }, ["end"] = { line = 6, character = 0 } },
    })
    elapsed[editor.name] = (vim.uv.hrtime() - start) / 1e6
    hints[editor.name] = reply.result
  end
  assert_true(#hints["utf-8"] > 4000, "every call is hinted:")
  local last = #hints["utf-8"]
  assert_eq(
    hints["utf-16"][last].position.character,
    vim.str_utfindex(line, "utf-16", hints["utf-8"][last].position.character),
    "the last hint is in UTF-16 units:"
  )
  assert_true(
    elapsed["utf-16"] < elapsed["utf-8"] + 150,
    ("recoding %d hints took %.0f ms over the utf-8 answer's %.0f ms:"):format(
      last,
      elapsed["utf-16"] - elapsed["utf-8"],
      elapsed["utf-8"]
    )
  )
end)

test("a publish on ASCII lines goes out as the analysis' own list", function()
  local D = require("andrew.fortran.lsp_diagnostics")
  local client = initialized_client(nil)
  local uri = project_document("ascii_mod.f90")
  open(client, uri, "module ascii_mod\n  integer :: mpi_tally\nend module ascii_mod\n")
  local published = publishes(client, uri, 1)[1].params.diagnostics
  assert_eq(#published, 1, "the reserved name is reported:")
  assert_true(D.source_lines(published) ~= nil, "with no copy made, nothing in it being recoded:")
end)

test("a publish is recoded against the text of its version", function()
  -- The save's analysis reads version 1; a change in the same read makes the
  -- line ASCII before the publish goes out.
  local wide = "      s = 'é😀é😀'; call MPI_Barrier(comm)"
  local plain = "      s = 'abcdef'; call MPI_Barrier(comm)"
  local function text_with(line)
    return "      subroutine s(comm)\n      include 'mpif.h'\n      integer comm\n      character*8 s\n"
      .. line
      .. "\n      end\n"
  end
  local client = initialized_client(nil)
  local uri = project_document("versioned_wide.f")
  open(client, uri, text_with(wide))
  local opened = publishes(client, uri, 1)[1].params
  local function barrier(params)
    return vim.tbl_filter(function(d)
      return d.range.start.line == 4
    end, params.diagnostics)[1]
  end
  local expected = vim.str_utfindex(wide, "utf-16", assert(wide:find("MPI_Barrier", 1, true)) - 1)
  assert_true(barrier(opened) ~= nil, "the short call is reported:")
  notify(client, "textDocument/didSave", { textDocument = { uri = uri } })
  notify(client, "textDocument/didChange", {
    textDocument = { uri = uri, version = 2 },
    contentChanges = { { text = text_with(plain) } },
  })
  local saved = publishes(client, uri, 2)[2].params
  assert_eq(saved.version, 1, "the save's publish is of version 1:")
  assert_eq(barrier(saved).range.start.character, expected, "in version 1's UTF-16 columns:")
end)

test("exit follows the protocol's exit code", function()
  local polite = initialized_client(nil)
  request(polite, "shutdown", nil)
  notify(polite, "exit", nil)
  assert_true(
    vim.wait(1000, function()
      return #polite.exit_codes > 0
    end, 10),
    "exit was acted on:"
  )
  assert_eq(polite.exit_codes[1], 0, "shutdown then exit is a clean end:")

  local abrupt = initialized_client(nil)
  notify(abrupt, "exit", nil)
  assert_true(
    vim.wait(1000, function()
      return #abrupt.exit_codes > 0
    end, 10),
    "exit was acted on:"
  )
  assert_eq(abrupt.exit_codes[1], 1, "exit with no shutdown is an error:")
end)

-- The process ---------------------------------------------------------------

--- Start the launcher as an editor would.
---@return vim.SystemObj
local function launch()
  return vim.system(
    { vim.v.progpath, "--headless", "-u", "NONE", "-i", "NONE", "-l", LAUNCHER },
    { stdin = true }
  )
end

test("the launcher serves a real pipe and ends with it", function()
  local server = launch()
  -- All three in one write: the hardest case for the shutdown reply, which
  -- is still queued when `exit` is read.
  server:write(
    stdio.encode({ jsonrpc = "2.0", id = 1, method = "initialize", params = { capabilities = {} } })
      .. stdio.encode({ jsonrpc = "2.0", id = 2, method = "shutdown" })
      .. stdio.encode({ jsonrpc = "2.0", method = "exit" })
  )
  local result = server:wait(20000)
  assert_eq(result.code, 0, "a clean exit (stderr: " .. tostring(result.stderr) .. "):")

  local stdout = result.stdout or ""
  assert_match(stdout, "^Content%-Length: ", "stdout starts with a frame:")
  local replies = stdio.decoder()(stdout)
  assert_eq(#replies, 2, "one reply per request and nothing else:")
  assert_eq(replies[1].id, 1)
  assert_eq(
    replies[1].result.capabilities.positionEncoding,
    "utf-16",
    "initialize was answered by the server, for an editor that offers no encoding:"
  )
  assert_eq(replies[2].id, 2, "the shutdown reply was written:")
end)

test("a closed stdin ends the process", function()
  local server = launch()
  server:write(
    stdio.encode({ jsonrpc = "2.0", id = 1, method = "initialize", params = { capabilities = {} } })
  )
  server:write(nil)
  local result = server:wait(20000)
  assert_eq(result.code, 1, "the server does not outlive its editor:")
end)

_H.finish()
