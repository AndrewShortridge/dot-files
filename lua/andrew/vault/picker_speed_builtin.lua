--- Speed on the info line for fzf-lua's BUILT-IN pickers (`grep`, `live_grep`,
--- `files`, ...): the time their command took, as picker_speed.lua shows it
--- for the pickers the vault builds itself.
---
---   fzf.live_grep(require("andrew.vault.picker_speed_builtin").timed(opts))
---
--- fzf-lua builds and runs these commands itself, for a live picker once per
--- query, in a headless child Neovim (`multiprocess`, fzf-lua shell.lua
--- stringify_mt / libuv.lua spawn_stdio). Its two hooks around that run time
--- it: `fn_preprocess` runs right before the command is built and spawned,
--- `fn_postprocess` once it has exited and every row is written (libuv.lua
--- spawn_stdio; shell.lua stringify when `multiprocess = false`). timed() sets
--- both. The pre-hook still runs fzf-lua's own preprocess first (the default
--- of every provider that has one) and then marks the start; the post-hook
--- writes the time to the picker's speed record, which its `--info-command`
--- reads. So the time is the command's run plus fzf-lua's per-row work
--- (icons, `file_ignore_patterns`), with the child's own start-up left out.
--- The command, the query, its escaping and `rg_glob` are fzf-lua's as before.
---
--- The hooks run in the child, so they are source strings without upvalues
--- (fzf-lua's rule for them) with their data written in: the record's path,
--- the painted text around the duration (colours resolved here, the child
--- has no colour scheme) and picker_speed.format_duration as bytecode.
---
--- Limits:
---   * Hooks force the child even where fzf-lua would hand fzf the bare
---     command (`multiprocess = 1` and nothing to transform). With file icons
---     or ignore patterns, as in every vault picker, the child runs anyway.
---   * With `file_icons = "mini"` fzf-lua replaces `fn_postprocess` with its
---     own (config.lua, normalize_opts), so no time is recorded and the info
---     line shows `matched/total` alone. This config uses nvim-web-devicons.
---   * `opts` must not carry `fn_preprocess` / `fn_postprocess` of its own.

local speed = require("andrew.vault.picker_speed")

local M = {}

--- Runs fzf-lua's preprocess, then marks the start.
local PREPROCESS = [[
return function(opts)
  require("fzf-lua.make_entry").preprocess(opts)
  opts.__picker_speed_started = vim.uv.hrtime()
  return opts
end
]]

--- Writes the time since the start mark to the record. Filled in with
--- string.format: record path, text before and after the duration, and
--- format_duration's bytecode in base64.
local POSTPROCESS = [[
local record_path, before_duration, after_duration = %q, %q, %q
local format_duration = loadstring(vim.base64.decode(%q))
return function(opts)
  local started = opts.__picker_speed_started
  if not started then
    return
  end
  local file = io.open(record_path, "w")
  if file then
    file:write(before_duration .. format_duration((vim.uv.hrtime() - started) / 1e6) .. after_duration)
    file:close()
  end
end
]]

--- `opts` (copied) for a built-in fzf-lua picker, with its command timed and
--- the time shown on the info line after `matched/total`.
---@param opts table fzf-lua options for the call
---@return table
function M.timed(opts)
  assert(
    opts.fn_preprocess == nil and opts.fn_postprocess == nil,
    "picker_speed_builtin.timed: opts already set fn_preprocess / fn_postprocess"
  )
  local live = speed.live()

  -- The info line's text for a 0ms run, split around its duration (the last
  -- occurrence of format_duration(0); everything else is separators).
  local zero_duration = speed.format_duration(0)
  local before_duration, after_duration =
    speed.suffix(0):match("^(.*)" .. vim.pesc(zero_duration) .. "(.-)$")

  local timed_opts = vim.tbl_extend("force", {}, opts)
  timed_opts.fzf_opts = live:fzf_opts(opts.fzf_opts)
  timed_opts.fn_preprocess = PREPROCESS
  timed_opts.fn_postprocess = string.format(
    POSTPROCESS,
    live.path,
    before_duration,
    after_duration,
    vim.base64.encode(string.dump(speed.format_duration, true))
  )
  return timed_opts
end

return M
