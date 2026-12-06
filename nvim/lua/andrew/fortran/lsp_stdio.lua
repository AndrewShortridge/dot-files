-- fortran-extras over stdio: the in-process server of andrew.fortran.lsp,
-- hosted for an editor that is not Neovim.
--
-- WHY THIS EXISTS
--
-- andrew.fortran.lsp is a Lua table handed to vim.lsp.start: no process, no
-- pipe. Helix, like every other editor, starts a language server as a process
-- and speaks JSON-RPC to its stdin and stdout. This module is the body of that
-- process. It runs inside a headless Neovim, so every provider runs unchanged
-- -- they go on reading buffers through vim.api -- and it adds the three
-- things an in-process server never needed:
--
--   * FRAMING. A `Content-Length` header around each JSON body, both ways.
--   * A DOCUMENT MIRROR. Inside Neovim the providers read the editor's own
--     buffer, which is why the server declares `change = 0`. Here the text
--     lives in another process, so the host asks for full-document sync and
--     keeps one scratch buffer per open document, named after the document's
--     path -- which is where the providers' `uri_to_buffer` finds it.
--   * THE WRITE EVENT. The providers drop their project caches on
--     BufWritePost. Nothing is written in this process, so didSave fires that
--     event for the mirror buffer.
--
-- Requests and notifications go through `lsp.server`, the same object
-- vim.lsp.start is given, so the two hosts cannot answer differently.
--
-- WHAT THIS PROCESS CANNOT SEE
--
--   * fortls. Hover leaves the standard intrinsics to fortls when fortls is
--     attached, and asks the client list to find out. The client list of this
--     process is empty; the editor says so instead, in its
--     initializationOptions: `{ "fortls": true }`.
--   * vim.g settings. There is no user config in this process, so the naming
--     convention lsp_diagnostics checks arrives in the same
--     initializationOptions: `{ "naming": { "module": [...], "type": [...],
--     "kind": [...] } }` (Lua patterns; see doc/fortran-extras.md).
--   * A build file written in the editor. The `-fopenmp` answer is cached per
--     project and dropped when a Makefile is written INSIDE Neovim; a Makefile
--     is not a Fortran document, so no didSave for it arrives here. Restart
--     the server after changing the flag.
--
-- Positions are bytes: the server declares `positionEncoding = "utf-8"` and an
-- editor that does not offer that encoding gets wrong columns on any line
-- holding a non-ASCII byte.
--
-- Run by scripts/fortran-extras-stdio.lua.

local lsp = require("andrew.fortran.lsp")
local nvim_compat = require("andrew.utils.nvim_compat")

local M = {}

local HEADER_END = "\r\n\r\n"

--- TextDocumentSyncKind.Full: every didChange carries the whole document.
local FULL_SYNC = 1

--- JSON-RPC InternalError.
local INTERNAL_ERROR = -32603

-- ---------------------------------------------------------------------------
-- Framing
-- ---------------------------------------------------------------------------

--- One JSON-RPC message as the bytes that go on the wire.
---@param message table
---@return string
function M.encode(message)
  local body = vim.json.encode(message)
  return "Content-Length: " .. #body .. HEADER_END .. body
end

--- A decoder for one input stream.
---
--- The returned function takes the bytes as they arrive, in chunks of any
--- size, and returns the messages those bytes completed. A JSON `null` decodes
--- to nil, which is what the providers were written against: Neovim's client
--- builds its params in Lua and leaves an absent field absent.
---@return fun(chunk: string): table[]
function M.decoder()
  local pending = ""
  return function(chunk)
    pending = pending .. chunk
    local messages = {} ---@type table[]
    while true do
      local header_last = pending:find(HEADER_END, 1, true)
      if not header_last then
        break
      end
      local length = tonumber(pending:sub(1, header_last):lower():match("content%-length:%s*(%d+)"))
      if not length then
        -- A header block that names no length frames nothing. Dropping it is
        -- the only way to reach the next message.
        pending = pending:sub(header_last + #HEADER_END)
      else
        local body_first = header_last + #HEADER_END
        local body_last = body_first + length - 1
        if #pending < body_last then
          break
        end
        local ok, message = pcall(
          vim.json.decode,
          pending:sub(body_first, body_last),
          { luanil = { object = true, array = true } }
        )
        pending = pending:sub(body_last + 1)
        if ok and type(message) == "table" then
          messages[#messages + 1] = message
        end
      end
    end
    return messages
  end
end

-- ---------------------------------------------------------------------------
-- The document mirror
-- ---------------------------------------------------------------------------

--- The lines a Neovim buffer holds for `text`.
---
--- A final newline ends the last line rather than starting an empty one, and a
--- CRLF document loses its carriage returns -- both as when Neovim reads the
--- file itself, so a provider sees the lines it sees in-process.
---@param text string
---@return string[]
local function buffer_lines(text)
  local lines = vim.split(text, "\r?\n")
  if lines[#lines] == "" then
    lines[#lines] = nil
  end
  return lines
end

--- The mirror buffer of each open document, by URI.
---@type table<string, integer>
local mirrors = {}

--- Start mirroring a document the editor opened.
---
--- `nofile`: the buffer carries the document's path as its name and never
--- touches the file -- no read, no swap file, no "changed on disk" prompt.
--- The filetype is the editor's language id when that is a Fortran filetype
--- and stays empty otherwise, so the providers' own filetype gate goes on
--- deciding what is Fortran.
---@param document { uri: string, languageId: string, text: string }
local function open(document)
  local bufnr = nvim_compat.uri_to_buffer(document.uri)
  vim.bo[bufnr].buftype = "nofile"
  vim.fn.bufload(bufnr)
  if lsp.FILETYPES[document.languageId] then
    vim.bo[bufnr].filetype = document.languageId
  end
  vim.api.nvim_buf_set_lines(bufnr, 0, -1, false, buffer_lines(document.text))
  mirrors[document.uri] = bufnr
end

--- What each document notification does to the mirror, before the server
--- itself is told.
---@type table<string, fun(params: table)>
local document_events = {
  ["textDocument/didOpen"] = function(params)
    open(params.textDocument)
  end,

  -- Full sync: the last change of the batch is the whole document.
  ["textDocument/didChange"] = function(params)
    local bufnr = mirrors[params.textDocument.uri]
    if bufnr then
      local changes = params.contentChanges
      vim.api.nvim_buf_set_lines(bufnr, 0, -1, false, buffer_lines(changes[#changes].text))
    end
  end,

  -- The providers invalidate on BufWritePost; see THE WRITE EVENT above.
  ["textDocument/didSave"] = function(params)
    local bufnr = mirrors[params.textDocument.uri]
    if bufnr then
      vim.api.nvim_exec_autocmds("BufWritePost", { buffer = bufnr, modeline = false })
    end
  end,

  -- Wiped, not hidden: BufWipeout is what empties the per-buffer caches.
  ["textDocument/didClose"] = function(params)
    local uri = params.textDocument.uri
    local bufnr = mirrors[uri]
    if bufnr then
      mirrors[uri] = nil
      vim.api.nvim_buf_delete(bufnr, { force = true })
    end
  end,
}

-- ---------------------------------------------------------------------------
-- The host
-- ---------------------------------------------------------------------------

--- Host the server for one client.
---
--- Returns the function to hand each decoded message to. Everything the
--- server says goes to `send`, as a message table; `on_exit` is called once,
--- with the process's exit code, when the client says `exit`.
---@param send fun(message: table)
---@param on_exit fun(code: integer)
---@return fun(message: table)
function M.host(send, on_exit)
  local shutdown_requested = false
  local rpc = lsp.server({
    notification = function(method, params)
      send({ jsonrpc = "2.0", method = method, params = params })
    end,
  })

  ---@param id integer|string
  ---@param method string
  ---@param params table
  local function request(id, method, params)
    if method == "initialize" then
      local options = params.initializationOptions
      lsp.declare_fortls(type(options) == "table" and options.fortls == true)
      -- The naming convention the diagnostics check (lsp_diagnostics rule 6).
      require("andrew.fortran.lsp_diagnostics").configure(options)
    elseif method == "shutdown" then
      shutdown_requested = true
    end
    rpc.request(method, params, function(err, result)
      if err then
        return send({ jsonrpc = "2.0", id = id, error = err })
      end
      if method == "initialize" then
        result.capabilities.textDocumentSync.change = FULL_SYNC
      end
      -- `result` must be on the wire even when there is none: vim.NIL is null.
      send({ jsonrpc = "2.0", id = id, result = result == nil and vim.NIL or result })
    end)
  end

  ---@param method string
  ---@param params table
  local function notify(method, params)
    if method == "exit" then
      rpc.notify(method)
      -- Scheduled like every reply, so a reply still queued (shutdown's, when
      -- both arrive in one read) is written before the process ends. The exit
      -- code is the protocol's: 0 only after a shutdown request.
      vim.schedule(function()
        on_exit(shutdown_requested and 0 or 1)
      end)
      return
    end
    local track = document_events[method]
    if track then
      track(params)
    end
    rpc.notify(method, params)
  end

  return function(message)
    local method = message.method
    if type(method) ~= "string" then
      -- A response. This server sends the client no requests.
      return
    end
    if message.id == nil then
      notify(method, message.params or {})
    else
      request(message.id, method, message.params or {})
    end
  end
end

-- ---------------------------------------------------------------------------
-- The process
-- ---------------------------------------------------------------------------

--- Serve one client on stdin and stdout until it says `exit` or closes stdin.
--- Does not return.
function M.serve()
  -- stdout is the wire and stderr the editor's log, which it reads by the
  -- line. Neovim's own vim.notify writes its message unterminated.
  ---@diagnostic disable-next-line: duplicate-set-field
  vim.notify = function(msg)
    io.stderr:write(tostring(msg), "\n")
  end

  local exit_code ---@type integer|nil
  local channel = 0

  --- A message the encoder refuses must not leave its request unanswered:
  --- the editor would wait out its timeout, holding back the other server's
  --- answer to the same request.
  ---@param message table
  local function send(message)
    local ok, frame = pcall(M.encode, message)
    if not ok then
      vim.notify(("fortran-extras: unencodable %s: %s"):format(message.method or "reply", frame))
      if message.method ~= nil or message.id == nil then
        return
      end
      frame = M.encode({
        jsonrpc = "2.0",
        id = message.id,
        error = { code = INTERNAL_ERROR, message = tostring(frame) },
      })
    end
    vim.fn.chansend(channel, frame)
  end

  local decode = M.decoder()
  local receive = M.host(send, function(code)
    exit_code = code
  end)

  channel = vim.fn.stdioopen({
    ---@param data string[]
    on_stdin = function(_, data)
      -- |channel-lines|: a lone empty string is the end of input. The editor
      -- is gone without saying `exit`.
      if #data == 1 and data[1] == "" then
        exit_code = exit_code or 1
        return
      end
      for _, message in ipairs(decode(table.concat(data, "\n"))) do
        local ok, err = pcall(receive, message)
        if not ok then
          vim.notify(("fortran-extras: %s failed: %s"):format(tostring(message.method), err))
        end
      end
    end,
  })

  -- `nvim -l` ends with its script, so the script is what waits. vim.wait
  -- runs the event loop: input, scheduled replies and the scanner's rg
  -- processes are all handled inside it, as they arrive.
  while exit_code == nil do
    vim.wait(60000, function()
      return exit_code ~= nil
    end, 60000)
  end
  os.exit(exit_code)
end

return M
