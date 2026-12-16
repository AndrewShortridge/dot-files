-- Spec for the project signature index (andrew.fortran.lsp_inlayhint
-- ensure_signatures) under writes: every request waiting on it is answered.
--
-- WHAT IT PINS
--
-- Hover, inlay hints, signature help, code actions and diagnostics all wait
-- on one index per project root, built by an asynchronous ripgrep pass and
-- dropped on every write. The index used to be dropped by REPLACING the
-- per-root cache entry, while the build in flight looked its entry up again
-- when it finished: the callers queued on the old entry were never called,
-- and a later build's callers were handed the earlier build's index. Inside
-- an editor that is a request that never returns -- a hover that hangs, a
-- file whose diagnostics never refresh after "save all".
--
-- Driven through the stdio host (andrew.fortran.lsp_stdio), as Helix and Zed
-- drive it: didSave is what fires BufWritePost there.
--
-- Discriminating power (each fails on the replace-the-entry cache):
--   * "a hover waiting on the index survives a save": the inlayHint and the
--     hover joined the build didOpen's diagnostics started, the save dropped
--     the entry, and the build answered only the caller that started it.
--   * "save all of two edited files refreshes both": the first file's
--     diagnostics waited on a build whose entry the second save replaced; only
--     the second file was ever published again.
--   * "requests interleaved with saves are all answered": the same loss, at
--     random, across hover, inlayHint and codeAction.

local _H =
  dofile((debug.getinfo(1, "S").source:gsub("^@", "")):match("^(.*)[/\\]") .. "/spec_helper.lua")
local test, assert_eq, assert_true = _H.test, _H.assert_eq, _H.assert_true

package.path = vim.fn.stdpath("config") .. "/lua/?.lua;" .. package.path

local stdio = require("andrew.fortran.lsp_stdio")
local nvim_compat = require("andrew.utils.nvim_compat")

-- Helpers -------------------------------------------------------------------

---@class FortranSignatureIndexSpecClient
---@field receive fun(message: table)
---@field sent table[]

---@return FortranSignatureIndexSpecClient
local function new_client()
  local sent = {} ---@type table[]
  local receive = stdio.host(
    ---@param message table
    function(message)
      sent[#sent + 1] = message
    end,
    function() end
  )
  return { receive = receive, sent = sent }
end

local next_id = 0

--- Send a request without waiting for it; returns its id.
---@param client FortranSignatureIndexSpecClient
---@param method string
---@param params table
---@return integer
local function send(client, method, params)
  next_id = next_id + 1
  client.receive({ jsonrpc = "2.0", id = next_id, method = method, params = params })
  return next_id
end

---@param client FortranSignatureIndexSpecClient
---@param method string
---@param params table
local function notify(client, method, params)
  client.receive({ jsonrpc = "2.0", method = method, params = params })
end

--- The replies to `ids`, by id, once every one has arrived (or the wait
--- times out: then the missing ones are absent).
---@param client FortranSignatureIndexSpecClient
---@param ids integer[]
---@return table<integer, table>
local function replies(client, ids)
  local got = {} ---@type table<integer, table>
  vim.wait(20000, function()
    for _, message in ipairs(client.sent) do
      if message.id ~= nil and message.method == nil then
        got[message.id] = message
      end
    end
    for _, id in ipairs(ids) do
      if not got[id] then
        return false
      end
    end
    return true
  end, 10)
  return got
end

--- The publishDiagnostics for `uri`, once there are `count` of them.
---@param client FortranSignatureIndexSpecClient
---@param uri string
---@param count integer
---@return table[]
local function publishes(client, uri, count)
  local found = {} ---@type table[]
  vim.wait(20000, function()
    found = vim.tbl_filter(function(message)
      return message.method == "textDocument/publishDiagnostics" and message.params.uri == uri
    end, client.sent)
    return #found >= count
  end, 10)
  return found
end

--- A fresh project (its own root, so its own index) holding `files`.
---@param files table<string, string[]> name -> lines
---@return table<string, string> uris by name
---@return table<string, string> paths by name
local function project(files)
  local root = vim.fn.tempname()
  vim.fn.mkdir(root .. "/.git", "p")
  local uris, paths = {}, {}
  for name, lines in pairs(files) do
    local path = root .. "/" .. name
    vim.fn.writefile(lines, path)
    uris[name], paths[name] = nvim_compat.uri_from_file_name(path), path
  end
  return uris, paths
end

---@return FortranSignatureIndexSpecClient
local function initialized_client()
  local client = new_client()
  assert_true(
    replies(client, { send(client, "initialize", { capabilities = {} }) })[next_id] ~= nil,
    "initialized:"
  )
  return client
end

---@param client FortranSignatureIndexSpecClient
---@param uri string
---@param lines string[]
local function open(client, uri, lines)
  notify(client, "textDocument/didOpen", {
    textDocument = {
      uri = uri,
      languageId = "fortran",
      version = 1,
      text = table.concat(lines, "\n") .. "\n",
    },
  })
end

local LIB = {
  "module lib", -- 1
  "contains", -- 2
  "  subroutine scale_it(factor, values)", -- 3
  "    real, intent(in) :: factor", -- 4
  "    real, intent(inout) :: values(:)", -- 5
  "    values = factor * values", -- 6
  "  end subroutine scale_it", -- 7
  "end module lib", -- 8
}

local MAIN = {
  "program main", -- 1
  "  use lib", -- 2
  "  include 'mpif.h'", -- 3
  "  integer :: rank, ierr", -- 4
  "  real :: v(3)", -- 5
  "  call MPI_Comm_rank(MPI_COMM_WORLD, rank, ierr)", -- 6
  "  call scale_it(2.0, v)", -- 7
  "end program main", -- 8
}

--- MAIN with its MPI call missing `ierror`: a diagnostic only the fresh text
--- produces.
local MAIN_EDITED = vim.list_extend(vim.list_slice(MAIN, 1, 5), {
  "  call MPI_Comm_rank(MPI_COMM_WORLD, rank)",
  "  call scale_it(2.0, v)",
  "end program main",
})

---@param list table[]
---@param code string
---@return boolean
local function has_code(list, code)
  for _, d in ipairs(list) do
    if d.code == code then
      return true
    end
  end
  return false
end

-- Tests ---------------------------------------------------------------------

test("a hover waiting on the index survives a save", function()
  local uris = project({ ["lib.f90"] = LIB, ["main.f90"] = MAIN })
  local client = initialized_client()
  open(client, uris["main.f90"], MAIN)
  -- didOpen's diagnostics start the build; the inlayHint and the hover join
  -- it; the save lands while all three wait.
  local inlay =
    send(client, "textDocument/inlayHint", { textDocument = { uri = uris["main.f90"] } })
  local hover = send(client, "textDocument/hover", {
    textDocument = { uri = uris["main.f90"] },
    position = { line = 5, character = assert(MAIN[6]:find("MPI_Comm_rank", 1, true)) },
  })
  notify(client, "textDocument/didSave", { textDocument = { uri = uris["main.f90"] } })
  local got = replies(client, { inlay, hover })
  assert_true(got[inlay] ~= nil, "the inlayHint waiting on the build is answered:")
  assert_true(got[hover] ~= nil, "the hover waiting on it too:")
  local contents = got[hover].result ~= vim.NIL and got[hover].result.contents or nil
  assert_true(
    contents and contents.value:find("MPI_Comm_rank", 1, true) ~= nil,
    "with the documentation:"
  )
end)

test("save all of two edited files refreshes both", function()
  local uris, paths = project({ ["lib.f90"] = LIB, ["a.f90"] = MAIN, ["b.f90"] = MAIN })
  local client = initialized_client()
  for _, name in ipairs({ "a.f90", "b.f90" }) do
    open(client, uris[name], MAIN)
    assert_eq(#publishes(client, uris[name], 1), 1, name .. " is published on open:")
  end
  -- The editor's "save all": both edited, both written, then both didSave in
  -- one burst.
  for _, name in ipairs({ "a.f90", "b.f90" }) do
    notify(client, "textDocument/didChange", {
      textDocument = { uri = uris[name], version = 2 },
      contentChanges = { { text = table.concat(MAIN_EDITED, "\n") .. "\n" } },
    })
    vim.fn.writefile(MAIN_EDITED, paths[name])
  end
  for _, name in ipairs({ "a.f90", "b.f90" }) do
    notify(client, "textDocument/didSave", { textDocument = { uri = uris[name] } })
  end
  for _, name in ipairs({ "a.f90", "b.f90" }) do
    local list = publishes(client, uris[name], 2)
    assert_eq(#list, 2, name .. " is published again after the save:")
    assert_eq(list[2].params.version, 2, name .. " for the saved text:")
    assert_true(
      has_code(list[2].params.diagnostics, "mpiArgumentCount"),
      name .. " with its new diagnostic:"
    )
  end
end)

test("requests interleaved with saves are all answered", function()
  local seed = 20261213
  math.randomseed(seed)
  local names = { "a.f90", "b.f90", "c.f90" }
  local uris, paths =
    project({ ["lib.f90"] = LIB, ["a.f90"] = MAIN, ["b.f90"] = MAIN, ["c.f90"] = MAIN })
  local client = initialized_client()
  local versions = {} ---@type table<string, integer>
  for _, name in ipairs(names) do
    open(client, uris[name], MAIN)
    versions[name] = 1
  end

  local ids = {} ---@type integer[]
  local function any_doc()
    local name = names[math.random(#names)]
    return name, { uri = uris[name] }
  end
  local actions = {
    function()
      local _, doc = any_doc()
      local lnum = math.random(#MAIN)
      local pos = { line = lnum - 1, character = math.random(0, #MAIN[lnum]) }
      ids[#ids + 1] = send(client, "textDocument/hover", { textDocument = doc, position = pos })
    end,
    function()
      local _, doc = any_doc()
      ids[#ids + 1] = send(client, "textDocument/inlayHint", { textDocument = doc })
    end,
    function()
      local _, doc = any_doc()
      local pos = { line = math.random(#MAIN) - 1, character = 0 }
      ids[#ids + 1] = send(client, "textDocument/codeAction", {
        textDocument = doc,
        range = { start = pos, ["end"] = pos },
        context = { diagnostics = {} },
      })
    end,
    function()
      local name, doc = any_doc()
      local lines = math.random(2) == 1 and MAIN or MAIN_EDITED
      versions[name] = versions[name] + 1
      notify(client, "textDocument/didChange", {
        textDocument = { uri = doc.uri, version = versions[name] },
        contentChanges = { { text = table.concat(lines, "\n") .. "\n" } },
      })
      vim.fn.writefile(lines, paths[name])
      notify(client, "textDocument/didSave", { textDocument = doc })
    end,
  }
  for _ = 1, 200 do
    actions[math.random(#actions)]()
    -- Now and then let a build finish, so saves land both during and between
    -- builds.
    if math.random(8) == 1 then
      vim.wait(math.random(0, 30))
    end
  end
  local got = replies(client, ids)
  local missing = vim.tbl_filter(function(id)
    return got[id] == nil
  end, ids)
  assert_eq(#missing, 0, ("seed %d: of %d requests, unanswered:"):format(seed, #ids))
end)

--- A project of 240 fixed-form files of 2,500 lines (600k lines, one
--- subroutine every 50); every tenth header opens its list on a continuation.
---@return string root
local function big_project()
  local root = vim.fn.tempname()
  vim.fn.mkdir(root .. "/.git", "p")
  for f = 1, 240 do
    local lines = {} ---@type string[]
    for s = 1, 50 do
      local name = ("s%d_%d"):format(f, s)
      if s % 10 == 0 then
        vim.list_extend(lines, { "      subroutine " .. name, "     $  (n, x)" })
      else
        lines[#lines + 1] = ("      subroutine %s(n, x)"):format(name)
      end
      for _ = 1, 47 do
        lines[#lines + 1] = "      x = x + n"
      end
      lines[#lines + 1] = "      end"
    end
    vim.fn.writefile(lines, ("%s/f%d.f"):format(root, f))
  end
  return root
end

test("the first build lets the event loop run, and reads every header", function()
  -- The build read and parsed every file in one callback: 1.6 s with the
  -- loop held on CHARMM's root, and over 200 ms on big_project. `(n,` opening
  -- on a continuation is the shape that crashed the old header walk
  -- (CHARMM's toppar/silicates/code/crystal.f).
  local root = big_project()
  local IH = require("andrew.fortran.lsp_inlayhint")
  local last, worst = vim.uv.hrtime(), 0
  local timer = assert(vim.uv.new_timer())
  timer:start(1, 1, function()
    local now = vim.uv.hrtime()
    worst, last = math.max(worst, now - last), now
  end)
  local answers = {} ---@type table<string, table>[]
  for _ = 1, 3 do
    IH.ensure_signatures(root, function(sigs)
      answers[#answers + 1] = sigs
    end)
  end
  vim.wait(60000, function()
    return #answers == 3
  end, 1)
  vim.wait(20)
  timer:stop()
  timer:close()
  vim.fn.delete(root, "rf")
  assert_eq(#answers, 3, "every waiter is answered: ")
  local sig = answers[3].s7_10
  assert_eq(
    table.concat(sig and sig.args or {}, ","),
    "n,x",
    "a header continued before its list: "
  )
  local count = 0
  for _, s in pairs(answers[1]) do
    count = count + (s.builtin and 0 or 1)
  end
  assert_eq(count, 240 * 50, "every subroutine is indexed: ")
  assert_true(worst < 100e6, ("the loop was held %.0f ms, budget 100:"):format(worst / 1e6))
end)

_H.finish()
