local M = {}

local config = require("andrew.vault.config")
local engine = require("andrew.vault.engine")
local date_utils = require("andrew.vault.date_utils")
local task_utils = require("andrew.vault.task_utils")
local notify = require("andrew.vault.notify")
local log = require("andrew.vault.vault_log").scope("task_notify")
local rows = require("andrew.vault.picker_rows")
local speed = require("andrew.vault.picker_speed")
local header = require("andrew.vault.picker_header")
local truncate = date_utils.truncate

--- @type number|nil  timestamp of last check
local last_check = nil

--- @type number|nil  timestamp when snooze expires
local snooze_until = nil

--- gen_cache for overdue tasks (generation-based, auto-invalidates on index change)
local _overdue_cache = task_utils.gen_cache(function(idx)
  if not idx:is_ready() then return {} end
  local today = engine.today()
  local all_items = task_utils.get_raw_tasks()
  local tasks = {}
  for _, item in ipairs(all_items) do
    local task = item.task
    if task.due and task.due ~= "" then
      local mark = task.status or " "
      if mark ~= "x" and mark ~= "-" then
        local days = date_utils.days_between(task.due, today)
        if days > 0 then
          local task_item = task_utils.build_task_item(task, item)
          -- Notify-specific defensive defaults and extra field
          task_item.line = task_item.line or 1
          task_item.text = task_item.text or ""
          task_item.status = mark
          task_item.days_overdue = days
          tasks[#tasks + 1] = task_item
        end
      end
    end
  end
  table.sort(tasks, function(a, b)
    if a.days_overdue ~= b.days_overdue then
      return a.days_overdue > b.days_overdue
    end
    return (a.priority or 99) < (b.priority or 99)
  end)
  return tasks
end)

-- ---------------------------------------------------------------------------
-- Helpers
-- ---------------------------------------------------------------------------

--- Collect overdue tasks from the vault index (via gen_cache).
--- @return number count, table[] tasks
local function find_overdue()
  local tasks = _overdue_cache.get() or {}
  return #tasks, tasks
end

-- ---------------------------------------------------------------------------
-- Notification
-- ---------------------------------------------------------------------------

--- Check for overdue tasks and notify the user.
--- Throttled by `config.task_notify.check_interval` and respects snooze.
local function check_overdue()
  local cfg = config.task_notify or {}
  if cfg.enabled == false then return end

  local now = vim.uv.now() / 1000 -- seconds

  -- Respect snooze
  if snooze_until and now < snooze_until then return end

  -- Throttle checks
  local interval = cfg.check_interval or 300
  if last_check and (now - last_check) < interval then return end
  last_check = now

  local count, tasks = find_overdue()
  if count == 0 then return end

  local style = cfg.style or "detail"
  local detail_limit = cfg.detail_limit or 3

  local lines = {}
  if style == "detail" then
    lines[#lines + 1] = string.format("Overdue tasks: %d", count)
    lines[#lines + 1] = ""
    for i = 1, math.min(count, detail_limit) do
      local t = tasks[i]
      local label = truncate(t.text, 50)
      lines[#lines + 1] = string.format("  [%dd] %s", t.days_overdue, label)
    end
    if count > detail_limit then
      lines[#lines + 1] = string.format("  ... and %d more", count - detail_limit)
    end
    lines[#lines + 1] = ""
    lines[#lines + 1] = "Run :VaultOverdue to see all"
  else
    -- "count" style
    lines[#lines + 1] = string.format("You have %d overdue task%s", count, count == 1 and "" or "s")
  end

  notify.info_lines_titled(lines, { title = "Vault" })

  -- Optional system notification via notify-send
  if cfg.system_notify then
    local summary = string.format("%d overdue task%s", count, count == 1 and "" or "s")
    vim.fn.jobstart({
      "notify-send",
      "--app-name=Neovim Vault",
      "--urgency=normal",
      "Vault: Overdue Tasks",
      summary,
    }, { detach = true })
  end
end

-- ---------------------------------------------------------------------------
-- Public API
-- ---------------------------------------------------------------------------

--- Open an fzf-lua picker listing all overdue tasks.
function M.list_overdue()
  local started = speed.start()
  local ok, fzf = pcall(require, "fzf-lua")
  if not ok then
    log.debug("require fzf-lua failed: %s", fzf)
    notify.warn("fzf-lua is required for :VaultOverdue")
    return
  end

  local count, tasks = find_overdue()
  if count == 0 then
    notify.info("no overdue tasks")
    return
  end

  local task_picker = require("andrew.vault.tasks")
  local task_rows = {} ---@type VaultTaskPickerRow[]
  for index, task in ipairs(tasks) do
    task_rows[index] = {
      status = task.status,
      text = rows.truncate(task_picker.row_text(task.text), 80),
      path = task.rel_path,
      line = task.line,
      badges = {
        rows.paint("error", rows.ICONS.overdue .. " " .. task.days_overdue .. "d"),
        task_picker.priority_badge(task.priority),
      },
    }
  end

  local lines = task_picker.file_rows(task_rows)
  -- find_overdue() sorts the most overdue first.
  local summary = "oldest " .. tasks[1].days_overdue .. "d"
  fzf.fzf_exec(lines, header.apply(engine.vault_fzf_opts("Overdue Tasks", {
    previewer = "builtin",
    fzf_opts = speed.fzf_opts(speed.since(started), summary, { ["--no-sort"] = "" }),
    actions = engine.vault_fzf_actions(),
  })))
end

--- Snooze overdue task notifications for the given number of minutes.
--- @param minutes number|nil  defaults to config.task_notify.snooze_minutes (60)
function M.snooze(minutes)
  local cfg = config.task_notify or {}
  minutes = minutes or cfg.snooze_minutes or 60
  snooze_until = (vim.uv.now() / 1000) + (minutes * 60)
  notify.info("overdue task notifications snoozed for " .. minutes .. " minutes")
end

--- Invalidate cached results (called when vault index changes).
function M.invalidate()
  last_check = nil
  _overdue_cache.invalidate()
end

--- Return stats for cache registration.
--- @return table
function M.stats()
  local tasks = _overdue_cache.get() or {}
  return {
    cached_count = #tasks,
    snoozed = snooze_until and (vim.uv.now() / 1000) < snooze_until or false,
  }
end

--- Set up commands, keymaps, and autocmds for overdue task notifications.
function M.setup()
  local cfg = config.task_notify or {}
  -- NOTE: no early return on cfg.enabled == false. config.task_notify.enabled
  -- gates only the AUTOMATIC overdue popup; the on-demand commands/keymap
  -- (:VaultOverdue, :VaultOverdueSnooze, <leader>vxd) stay registered either way,
  -- as config.lua documents. The automatic path is gated in M.on_buf_enter below
  -- (and check_overdue() self-gates as a second line of defence).
  local auto = cfg.enabled ~= false

  local palette = require("andrew.vault.command_palette")

  -- Commands
  vim.api.nvim_create_user_command("VaultOverdue", function()
    M.list_overdue()
  end, { desc = "List overdue vault tasks" })

  vim.api.nvim_create_user_command("VaultOverdueSnooze", function(opts)
    local minutes = tonumber(opts.args)
    M.snooze(minutes)
  end, {
    desc = "Snooze overdue task notifications",
    nargs = "?",
  })

  -- Keymap
  vim.keymap.set("n", "<leader>vxd", function()
    M.list_overdue()
  end, { desc = "Vault: overdue tasks" })

  -- BufEnter autocmd removed: now dispatched via event_dispatch.lua ->
  -- M.on_buf_enter, which is gated on `enabled` there. Nothing automatic is
  -- registered here, so `auto` is only recorded for introspection/debugging.
  M._auto_enabled = auto

  -- Register with engine cache system
  engine.register_cache({
    name = "task_notify",
    module = M,
    invalidate = M.invalidate,
    stats = M.stats,
  })

  do
    local profiler = require("andrew.vault.memory_profiler")
    profiler.register_cache({
      name = "task_notify",
      get_size = function()
        local tasks = _overdue_cache.get()
        return tasks and #tasks or 0
      end,
      get_capacity = function() return nil end,
      get_hits = function() return _overdue_cache.get_hits() end,
      get_misses = function() return _overdue_cache.get_misses() end,
      get_evictions = function() return 0 end,
    })
  end

  -- Palette registrations
  palette.register_command("VaultOverdue", "List overdue vault tasks", "Tasks", M.list_overdue, "<leader>vxd")
  palette.register_command("VaultOverdueSnooze", "Snooze overdue task notifications", "Tasks", M.snooze)
end

--- Called by event_dispatch.lua on BufEnter for vault markdown buffers.
function M.on_buf_enter()
  -- Automatic popup path only: disabled by config.task_notify.enabled = false.
  -- The on-demand commands/keymap registered in setup() are unaffected.
  if (config.task_notify or {}).enabled == false then return end
  local vault_index = require("andrew.vault.vault_index")
  local idx = vault_index.current()
  if idx then
    idx:wait_for_ready(function()
      vim.schedule(function()
        check_overdue()
      end)
    end, "task_notify.overdue")
  end
end

return M
