-- Running long work in slices on the event loop.
--
-- The work runs as a coroutine that yields every SLICE_NS, so a request that
-- arrives meanwhile waits at most one slice instead of the whole run. Each
-- loop of the work calls `pause` once per item; the pause reads the clock
-- every CHECK_EVERY calls. A synchronous caller passes `noop` instead and
-- runs the same code path, so a sliced result is the whole one.
-- Measurements: lsp_diagnostics.lua (analysis), scan.lua (document build).

local M = {}

--- Run time of one slice. Short enough that a request waits at most about
--- this long; long enough that the turns of the event loop between slices
--- cost little of the work.
M.SLICE_NS = 4e6

--- Pause calls between clock reads: 64 lines of the slowest loop (the line
--- scan, about 12 us a line) is under 1 ms.
M.CHECK_EVERY = 64

--- Does nothing: the pause of work run whole, the cancel of work that is
--- over.
function M.noop() end

--- A pause for code running in a coroutine: yields once the current slice
--- has run SLICE_NS, and starts a new slice when resumed.
---@return fun()
function M.pause()
  local calls, deadline = 0, vim.uv.hrtime() + M.SLICE_NS
  return function()
    calls = calls + 1
    if calls < M.CHECK_EVERY then
      return
    end
    calls = 0
    if vim.uv.hrtime() >= deadline then
      coroutine.yield()
      deadline = vim.uv.hrtime() + M.SLICE_NS
    end
  end
end

--- Run `work(pause)` in slices, one turn of the event loop between them (a
--- timer, so pending input is read: a chain of vim.schedule callbacks would
--- be drained before the loop polls again), then call `done` with its
--- result, or with nil when it raised.
---
--- Returns `cancel`: after it, no slice runs and `done` is not called; and
--- `finish`: runs every remaining slice now, so `done` has been called when
--- it returns (a caller that needs the result immediately). Both are no-ops
--- once the work is over.
---@param work fun(pause: fun()): any
---@param done fun(result: any)
---@return fun() cancel
---@return fun() finish
function M.run(work, done)
  local over = false
  local co = coroutine.create(function()
    return work(M.pause())
  end)
  --- Resume once; true when the work is over (and `done` called).
  ---@return boolean
  local function resume()
    local ok, result = coroutine.resume(co)
    if ok and coroutine.status(co) ~= "dead" then
      return false
    end
    over = true
    done(ok and result or nil)
    return true
  end
  local function step()
    if not over and not resume() then
      vim.defer_fn(step, 0)
    end
  end
  step()
  return function()
    over = true
  end, function()
    local finished = over
    while not finished do
      finished = resume()
    end
  end
end

return M
