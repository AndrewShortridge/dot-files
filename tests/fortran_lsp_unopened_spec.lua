-- Spec: fortran-extras answers nothing about a document the client has not
-- opened, and reads no file to do so.
--
-- WHAT IT PINS
--
-- The providers once found a request's document with `uri_to_buffer`, and
-- documentHighlight and prepareCallHierarchy then LOADED the file when no
-- buffer held it: an answer computed from the text on disk, which the editor
-- may have changed, and a buffer left loaded for a document nobody opened.
-- Every provider now goes through lsp.open_buffer.
--
-- The file on disk is one every provider would answer about -- an MPI call
-- under the cursor, a variable used twice, a call that takes argument hints
-- -- so a provider that read it would return something, and the spec checks
-- that each returns nothing and that no buffer is loaded for the file. Both
-- hosts are covered: in Neovim (open_buffer asks the buffer list) and on the
-- stdio host (lsp.declare_documents names the open documents; any other URI
-- is not open). On the stdio host a UTF-16 editor's request is recoded at
-- the boundary; that must not read the file either.
--
-- Run with: nvim --headless -u NONE -l tests/fortran_lsp_unopened_spec.lua

---@type SpecHelper
local _H =
  dofile((debug.getinfo(1, "S").source:gsub("^@", "")):match("^(.*)[/\\]") .. "/spec_helper.lua")
local test, assert_eq, assert_true = _H.test, _H.assert_eq, _H.assert_true
local assert_deep_eq = _H.assert_deep_eq

package.path = vim.fn.stdpath("config") .. "/lua/?.lua;" .. package.path

local lsp = require("andrew.fortran.lsp")
local nvim_compat = require("andrew.utils.nvim_compat")

local SOURCE = {
  "program main",
  "  include 'mpif.h'",
  "  integer :: rank, ierr",
  "  call MPI_Comm_rank(MPI_COMM_WORLD, rank, ierr)",
  "  print *, rank",
  "end program main",
}

--- A project holding one Fortran file written from SOURCE; its path.
---@param name string
---@return string path
local function write_project(name)
  local dir = vim.fn.tempname()
  vim.fn.mkdir(dir .. "/.git", "p")
  local path = dir .. "/" .. name
  vim.fn.writefile(SOURCE, path)
  return path
end

--- The requests, each at a position its provider would answer for in SOURCE.
---@param uri string
---@return { method: string, params: table }[]
local function requests(uri)
  local doc = { uri = uri }
  local on_call = { line = 3, character = 10 } -- MPI_Comm_rank
  return {
    { method = "textDocument/hover", params = { textDocument = doc, position = on_call } },
    { method = "textDocument/completion", params = { textDocument = doc, position = on_call } },
    {
      method = "textDocument/documentHighlight",
      params = { textDocument = doc, position = { line = 2, character = 14 } },
    },
    {
      method = "textDocument/prepareCallHierarchy",
      params = { textDocument = doc, position = on_call },
    },
    {
      method = "textDocument/codeAction",
      params = {
        textDocument = doc,
        range = { start = { line = 0, character = 0 }, ["end"] = { line = 5, character = 0 } },
        context = { diagnostics = {} },
      },
    },
    {
      method = "textDocument/signatureHelp",
      params = { textDocument = doc, position = { line = 3, character = 38 } },
    },
    {
      method = "textDocument/inlayHint",
      params = {
        textDocument = doc,
        range = { start = { line = 0, character = 0 }, ["end"] = { line = 5, character = 0 } },
      },
    },
  }
end

--- Dispatch one request and wait for its answer, which must come.
---@param method string
---@param params table
---@return any
local function ask(method, params)
  local done, answer = false, nil ---@type boolean, any
  lsp.dispatch(method, params, function(_, result)
    done, answer = true, result
  end)
  assert_true(
    vim.wait(10000, function()
      return done
    end, 5),
    method .. " called back:"
  )
  return answer
end

--- Dispatch every request and the didSave notification about `path`, which
--- no client opened; each must answer nothing, and no buffer may be loaded.
---@param path string
local function assert_silent(path)
  local uri = nvim_compat.uri_from_file_name(path)
  for _, r in ipairs(requests(uri)) do
    local answer = ask(r.method, r.params)
    assert_true(
      answer == nil or (type(answer) == "table" and vim.tbl_isempty(answer)),
      r.method .. " answered nothing:"
    )
  end
  local published = false
  lsp.notifications["textDocument/didSave"]({ textDocument = { uri = uri } }, function()
    published = true
  end)
  assert_eq(published, false, "no diagnostics for an unopened document:")
  assert_eq(vim.fn.bufloaded(path), 0, "no buffer was loaded from the file:")
end

test("in Neovim, a URI no buffer holds answers nothing", function()
  local path = write_project("nvim.f90")
  assert_silent(path)

  -- The control: opened, the same document answers at the same positions.
  local buf = vim.fn.bufadd(path)
  vim.fn.bufload(buf)
  vim.bo[buf].filetype = "fortran"
  local r = requests(nvim_compat.uri_from_file_name(path))
  assert_true(ask(r[1].method, r[1].params) ~= nil, "open, the hover answers:")
  assert_true(ask(r[3].method, r[3].params) ~= nil, "open, the highlight answers:")
  vim.api.nvim_buf_delete(buf, { force = true })
end)

test("on the stdio host, a URI the editor has not opened answers nothing", function()
  lsp.declare_documents({})
  local path = write_project("stdio.f90")
  assert_silent(path)
  assert_eq(vim.fn.bufnr(path), -1, "and not even an unloaded buffer was made for it:")
end)

--- The file readers a recoding host could reach, each replaced by a stub
--- that counts its calls; `restore` puts the originals back.
---@return table<string, integer> calls, fun() restore
local function count_file_reads()
  local calls = {} ---@type table<string, integer>
  local saved = {} ---@type { owner: table, key: string, fn: function }[]
  local function stub(owner, key, label)
    local fn = owner[key]
    saved[#saved + 1] = { owner = owner, key = key, fn = fn }
    owner[key] = function(...)
      calls[label] = (calls[label] or 0) + 1
      return fn(...)
    end
  end
  stub(vim.fn, "filereadable", "vim.fn.filereadable")
  stub(vim.fn, "readfile", "vim.fn.readfile")
  stub(io, "open", "io.open")
  stub(io, "lines", "io.lines")
  stub(vim.uv, "fs_open", "vim.uv.fs_open")
  return calls,
    function()
      for _, s in ipairs(saved) do
        s.owner[s.key] = s.fn
      end
    end
end

test("a UTF-16 editor's request about an unopened document reads no file", function()
  local stdio = require("andrew.fortran.lsp_stdio")
  local path = write_project("utf16.f90")
  -- Non-ASCII on every line: a host that recoded against the file would
  -- have to read it to find that out.
  local lines = vim.tbl_map(function(l)
    return l .. " ! é"
  end, SOURCE)
  vim.fn.writefile(lines, path)
  local uri = nvim_compat.uri_from_file_name(path)
  local replies = {} ---@type table<integer, table>
  local receive = stdio.host(function(message)
    if message.id then
      replies[message.id] = message
    end
  end, function() end)
  receive({ jsonrpc = "2.0", id = 0, method = "initialize", params = { capabilities = {} } })
  assert_true(
    vim.wait(10000, function()
      return replies[0] ~= nil
    end, 5),
    "initialize was answered:"
  )
  assert_eq(replies[0].result.capabilities.positionEncoding, "utf-16", "the editor counts UTF-16:")

  local calls, restore = count_file_reads()
  local ok, err = pcall(function()
    for id, r in ipairs(requests(uri)) do
      receive({ jsonrpc = "2.0", id = id, method = r.method, params = r.params })
      assert_true(
        vim.wait(10000, function()
          return replies[id] ~= nil
        end, 5),
        r.method .. " was answered:"
      )
      local result = replies[id].result
      assert_true(
        result == vim.NIL or (type(result) == "table" and vim.tbl_isempty(result)),
        r.method .. " answered nothing:"
      )
    end
  end)
  restore()
  assert_true(ok, tostring(err))
  assert_deep_eq(calls, {}, "no file was read:")
  assert_eq(vim.fn.bufnr(path), -1, "and no buffer was made for it:")
end)

_H.finish()
