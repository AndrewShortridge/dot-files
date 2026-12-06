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
--   2. Full sync. The server's own `change = 0` is right inside Neovim and
--      would starve the mirror here: the editor would send didOpen and never
--      a didChange.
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
--   * "initialize asks for the whole document on every change" fails if the
--     host stops overriding `change`, and also if it does so by editing
--     lsp.capabilities() itself, which would turn sync on inside Neovim.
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

test("a JSON null arrives as an absent field", function()
  local body = '{"jsonrpc":"2.0","id":3,"method":"shutdown","params":null}'
  local messages = stdio.decoder()("Content-Length: " .. #body .. "\r\n\r\n" .. body)
  assert_eq(#messages, 1)
  assert_nil(messages[1].params, "null is nil, not vim.NIL:")
end)

-- The mirror ----------------------------------------------------------------

test("initialize asks for the whole document on every change", function()
  local reply = request(new_client(), "initialize", { capabilities = {} })
  assert_eq(reply.result.capabilities.textDocumentSync.change, 1, "full sync over stdio:")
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
  local autocmd = vim.api.nvim_create_autocmd("BufWritePost", {
    -- A pattern, as every provider's invalidation autocmd has.
    pattern = "*.f90",
    ---@param ev vim.api.keyset.create_autocmd.callback_args
    callback = function(ev)
      written[#written + 1] = ev.buf
    end,
  })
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

--- An editor that offers utf-8, as Helix does. Offering none means UTF-16.
local UTF8_EDITOR = { general = { positionEncodings = { "utf-8", "utf-32", "utf-16" } } }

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
