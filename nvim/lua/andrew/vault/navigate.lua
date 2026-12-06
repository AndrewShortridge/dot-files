local engine = require("andrew.vault.engine")
local config = require("andrew.vault.config")
local fm_parser = require("andrew.vault.frontmatter_parser")
local fzf_look = require("andrew.utils.fzf_look")
local link_utils = require("andrew.vault.link_utils")
local notify = require("andrew.vault.notify")
local log = require("andrew.vault.vault_log").scope("navigate")
local semaphore = require("andrew.vault.process_semaphore")
local pat = require("andrew.vault.patterns")
local rows = require("andrew.vault.picker_rows")
local speed = require("andrew.vault.picker_speed")
local header = require("andrew.vault.picker_header")

local M = {}

local _weekly_cache = { dir_mtime = 0, reviews = nil }

--- Build the file actions (edit / split / vsplit / tab) of a picker whose rows
--- are looked up in `path_map` with their colour stripped. A row with no entry
--- (a group header) does nothing on any key.
--- @param path_map table<string, string|nil> mapping from uncoloured row to file path
--- @return table actions table suitable for fzf-lua
local function make_file_actions(path_map)
  ---@param command string
  ---@return fun(selected: string[]|nil)
  local function open_with(command)
    return function(selected)
      local path = selected and selected[1] and path_map[rows.strip(selected[1])]
      if path then
        vim.cmd(command .. " " .. vim.fn.fnameescape(path))
      end
    end
  end
  return {
    ["default"] = header.action(open_with("edit"), "open"),
    ["ctrl-s"] = open_with("split"),
    ["ctrl-v"] = open_with("vsplit"),
    ["ctrl-t"] = open_with("tabedit"),
  }
end

local function notify_no_weekly_reviews()
  notify.info("no weekly reviews found")
end

-- =============================================================================
-- Helpers
-- =============================================================================

--- Extract a YYYY-MM-DD date from the current buffer's filename.
--- Returns nil if the buffer name does not contain a date.
---@return string|nil date in YYYY-MM-DD format
local function current_date()
  local bufname = vim.api.nvim_buf_get_name(0)
  if bufname == "" then
    return nil
  end
  local basename = link_utils.get_basename(bufname)
  return basename:match("(%d%d%d%d%-%d%d%-%d%d)")
end

--- Create a daily log for `date` using the template (with carry-forward).
---@param date string YYYY-MM-DD
local function create_daily(date)
  local daily_log = require("andrew.vault.templates.daily_log")
  local content = daily_log.generate(engine, date)
  engine.write_note(config.dirs.log .. "/" .. date, content)
end

--- Open a daily log file. If it does not exist, prompt to create it.
--- When `auto_create` is true, creates without prompting.
---@param date string YYYY-MM-DD
---@param auto_create? boolean
local function open_daily(date, auto_create)
  local path = engine.vault_path .. "/" .. config.dirs.log .. "/" .. date .. ".md"
  if vim.fn.filereadable(path) == 1 then
    vim.cmd("edit " .. vim.fn.fnameescape(path))
    return
  end

  if auto_create then
    engine.run(function()
      create_daily(date)
    end)
  else
    engine.run(function()
      local choice = engine.select(
        { "Create daily log", "Cancel" },
        { prompt = "No daily log for " .. date }
      )
      if choice == "Create daily log" then
        create_daily(date)
      end
    end)
  end
end

--- Use ripgrep to find vault files whose frontmatter contains a specific subtype.
--- Calls `callback` with a list of absolute file paths (empty list on failure).
---@param subtype string the subtype value to search for (e.g. "weekly-review")
---@param callback fun(paths: string[])
local function find_by_subtype(subtype, callback)
  local log_dir = engine.vault_path .. "/" .. config.dirs.log
  if vim.fn.isdirectory(log_dir) == 0 then
    log.debug("find_by_subtype(%s): directory missing: %s", subtype, log_dir)
    callback({})
    return
  end
  local cmd = {
    "rg", "--files-with-matches", "--no-heading", "--glob", "*.md",
    "^subtype:\\s*" .. subtype, log_dir,
  }
  semaphore.acquire(semaphore.rg_semaphore(), function(release)
    vim.system(cmd, { text = true }, function(result)
      release()
      vim.schedule(function()
        if result.code ~= 0 then
          log.debug("find_by_subtype(%s): ripgrep exited with code %d", subtype, result.code)
          callback({})
          return
        end
        local files = {}
        local stdout = result.stdout or ""
        if stdout ~= "" then
          for line in stdout:gmatch(pat.LINE_NONEMPTY) do
            if line ~= "" then
              files[#files + 1] = line
            end
          end
        end
        callback(files)
      end)
    end)
  end)
end

--- Build a sorted list of weekly review files with metadata.
--- Each entry is { path = string, week_of = string, basename = string }.
--- Sorted newest first by week_of date (falls back to file mtime).
--- Calls `callback` with the sorted entries list.
---@param callback fun(entries: table[])
local function get_weekly_reviews_sorted(callback)
  -- Check directory mtime to decide whether to use cached results
  local log_dir = engine.vault_path .. "/" .. config.dirs.log
  local dir_stat = vim.uv.fs_stat(log_dir)
  local dir_mtime = dir_stat and dir_stat.mtime.sec or 0

  if _weekly_cache.reviews and _weekly_cache.dir_mtime == dir_mtime then
    log.debug("get_weekly_reviews_sorted: using cached results (%d entries)", #_weekly_cache.reviews)
    callback(_weekly_cache.reviews)
    return
  end

  -- A plain value: find_by_subtype() puts it in a ripgrep regex, where the
  -- Lua-pattern spelling "weekly%-review" matches nothing.
  find_by_subtype("weekly-review", function(files)
    local entries = {}
    for _, fpath in ipairs(files) do
      local week_of = fm_parser.file_field(fpath, "week_of")
      if not week_of then
        -- Fall back to file modification time
        local stat = vim.uv.fs_stat(fpath)
        if stat then
          week_of = os.date("%Y-%m-%d", stat.mtime.sec)
        end
      end
      if week_of then
        entries[#entries + 1] = {
          path = fpath,
          week_of = week_of,
          basename = link_utils.get_tail(fpath),
        }
      end
    end
    table.sort(entries, function(a, b)
      return a.week_of > b.week_of
    end)

    -- Cache the results with current directory mtime
    _weekly_cache.dir_mtime = dir_mtime
    _weekly_cache.reviews = entries
    log.debug("get_weekly_reviews_sorted: rebuilt cache (%d entries, dir_mtime=%d)", #entries, dir_mtime)

    callback(entries)
  end)
end

-- =============================================================================
-- Daily Navigation
-- =============================================================================

--- Navigate to the previous day's daily log.
--- If the current buffer is a daily log, goes to the day before it.
--- Otherwise, goes to yesterday from today.
function M.daily_prev()
  local date = current_date() or engine.today()
  open_daily(engine.date_offset_from(date, -1))
end

--- Navigate to the next day's daily log.
--- If the current buffer is a daily log, goes to the day after it.
--- Otherwise, goes to tomorrow from today.
function M.daily_next()
  local date = current_date() or engine.today()
  open_daily(engine.date_offset_from(date, 1))
end

--- Open today's daily log, auto-creating from template if it doesn't exist.
function M.daily_today()
  open_daily(engine.today(), true)
end

--- Open a daily log by explicit date string, with optional auto-creation.
--- Public wrapper around open_daily() for use by other modules (e.g., temporal aliases).
---@param date string YYYY-MM-DD
---@param auto_create? boolean
function M.open_daily_by_date(date, auto_create)
  open_daily(date, auto_create)
end

--- Show all daily logs in fzf-lua picker, sorted newest first.
function M.daily_list()
  local started = speed.start()
  local log_dir = engine.vault_path .. "/" .. config.dirs.log
  if vim.fn.isdirectory(log_dir) == 0 then
    notify.directory_not_found(config.dirs.log)
    return
  end

  local logs = {}
  local handle = vim.uv.fs_scandir(log_dir)
  if handle then
    while true do
      local name, _ = vim.uv.fs_scandir_next(handle)
      if not name then break end
      if name:match(pat.ISO_DATE_MD) then
        logs[#logs + 1] = name
      end
    end
  end

  if #logs == 0 then
    notify.info("no daily logs found")
    return
  end

  -- Sort newest first (reverse lexicographic works for YYYY-MM-DD)
  table.sort(logs, function(a, b)
    return a > b
  end)

  -- Leading cells: the date and its weekday, aligned; the row opens the
  -- vault-relative log path against the picker's cwd (the vault).
  local date_cells = {} ---@type VaultPickerCell[][]
  for index, name in ipairs(logs) do
    local year, month, day = name:match("^(%d%d%d%d)%-(%d%d)%-(%d%d)")
    local noon = os.time({ year = year, month = month, day = day, hour = 12 })
    date_cells[index] = { { name:sub(1, 10), "text" }, { os.date("%a", noon) --[[@as string]], "muted" } }
  end
  local log_rows = {} ---@type string[]
  for index, leading_text in ipairs(rows.columns(date_cells)) do
    log_rows[index] = rows.file_row({
      icon = rows.ICONS.day,
      badges = { leading_text },
      path = config.dirs.log .. "/" .. logs[index],
    })
  end

  require("fzf-lua").fzf_exec(log_rows, header.apply(engine.vault_fzf_opts("Daily logs", {
    previewer = "builtin",
    actions = engine.vault_fzf_actions(),
    fzf_opts = speed.fzf_opts(speed.since(started)),
  })))
end

-- =============================================================================
-- Weekly Review Navigation
-- =============================================================================

--- Show all weekly review files in fzf-lua picker, sorted newest first.
function M.weekly_list()
  local started = speed.start()
  get_weekly_reviews_sorted(function(entries)
    if #entries == 0 then
      notify_no_weekly_reviews()
      return
    end

    local week_labels = {} ---@type string[]
    local week_width = 0
    for index, e in ipairs(entries) do
      week_labels[index] = tostring(e.week_of)
      week_width = math.max(week_width, rows.width(week_labels[index]))
    end
    local review_rows = {} ---@type string[]
    for index, e in ipairs(entries) do
      review_rows[index] = rows.file_row({
        icon = rows.ICONS.week,
        badges = { rows.pad(rows.paint("text", week_labels[index]), week_width) },
        path = rows.relative(e.path, engine.vault_path),
      })
    end

    require("fzf-lua").fzf_exec(review_rows, header.apply(fzf_look.titled("Weekly reviews", {
      cwd = engine.vault_path,
      previewer = "builtin",
      actions = engine.vault_fzf_actions(),
      fzf_opts = speed.fzf_opts(speed.since(started)),
    })))
  end)
end

--- Navigate to an adjacent weekly review in the sorted list.
--- Entries are sorted newest first, so direction +1 = older, -1 = newer.
--- If the current buffer is not a weekly review, opens the most recent one.
---@param direction integer +1 for older (prev), -1 for newer (next)
local function navigate_weekly(direction)
  local bufpath = vim.api.nvim_buf_get_name(0)
  get_weekly_reviews_sorted(function(entries)
    if #entries == 0 then
      notify_no_weekly_reviews()
      return
    end

    local current_idx = nil
    for i, e in ipairs(entries) do
      if e.path == bufpath then
        current_idx = i
        break
      end
    end

    if current_idx then
      local target = current_idx + direction
      if target < 1 or target > #entries then
        local msg = direction > 0 and "no older weekly review" or "no newer weekly review"
        notify.info(msg)
        return
      end
      vim.cmd("edit " .. vim.fn.fnameescape(entries[target].path))
    else
      -- Not in a weekly review; go to the most recent one
      vim.cmd("edit " .. vim.fn.fnameescape(entries[1].path))
    end
  end)
end

--- Navigate to the previous weekly review.
--- If currently in a weekly review, goes to the one before it.
--- Otherwise, goes to the most recent weekly review.
function M.weekly_prev()
  navigate_weekly(1)
end

--- Navigate to the next weekly review.
--- If currently in a weekly review, goes to the one after it.
--- Otherwise, goes to the most recent weekly review.
function M.weekly_next()
  navigate_weekly(-1)
end

-- =============================================================================
-- All Reviews List
-- =============================================================================

--- Show ALL review types (weekly, monthly, quarterly, yearly) in a single fzf-lua picker.
--- Uses ripgrep to find files with subtype matching any review pattern.
function M.review_list()
  local started = speed.start()
  local log_dir = engine.vault_path .. "/" .. config.dirs.log
  if vim.fn.isdirectory(log_dir) == 0 then
    notify.directory_not_found(config.dirs.log)
    return
  end

  -- Search for any review subtype in frontmatter
  local cmd = {
    "rg", "--files-with-matches", "--no-heading", "--glob", "*.md",
    "^subtype:\\s*\\S*-review", log_dir,
  }
  semaphore.acquire(semaphore.rg_semaphore(), function(release)
    vim.system(cmd, { text = true }, function(result)
      release()
      vim.schedule(function()
        local files = {}
        if result.code == 0 and result.stdout and result.stdout ~= "" then
          for line in result.stdout:gmatch(pat.LINE_NONEMPTY) do
            if line ~= "" then
              files[#files + 1] = line
            end
          end
        end

        if #files == 0 then
          notify.info("no reviews found")
          return
        end

        -- Build entries with subtype for grouping
        local entries = {}
        for _, fpath in ipairs(files) do
          local subtype = fm_parser.file_field(fpath, "subtype") or "unknown"
          local week_of = fm_parser.file_field(fpath, "week_of") or ""
          local date_field = fm_parser.file_field(fpath, "date") or week_of
          entries[#entries + 1] = {
            path = fpath,
            subtype = subtype,
            date = date_field,
            basename = link_utils.get_tail(fpath),
          }
        end

        -- Sort by subtype group (yearly > quarterly > monthly > weekly), then by date newest first
        local type_order = {
          ["yearly-review"] = 1,
          ["quarterly-review"] = 2,
          ["monthly-review"] = 3,
          ["weekly-review"] = 4,
        }
        table.sort(entries, function(a, b)
          local oa = type_order[a.subtype] or 99
          local ob = type_order[b.subtype] or 99
          if oa ~= ob then
            return oa < ob
          end
          return a.date > b.date
        end)

        -- The info line counts reviews per subtype: fzf's total also counts
        -- the group header rows.
        local subtype_labels = {} ---@type string[]
        local subtype_counts = {} ---@type table<string, integer>
        for _, e in ipairs(entries) do
          if not subtype_counts[e.subtype] then
            subtype_labels[#subtype_labels + 1] = e.subtype
            subtype_counts[e.subtype] = 0
          end
          subtype_counts[e.subtype] = subtype_counts[e.subtype] + 1
        end
        local count_texts = {} ---@type string[]
        for _, subtype in ipairs(subtype_labels) do
          count_texts[#count_texts + 1] = subtype_counts[subtype] .. " " .. subtype:gsub("%-review$", "")
        end

        local review_icons = {
          ["yearly-review"] = rows.ICONS.month,
          ["quarterly-review"] = rows.ICONS.month,
          ["monthly-review"] = rows.ICONS.month,
          ["weekly-review"] = rows.ICONS.week,
        }
        local date_width = 0
        for _, e in ipairs(entries) do
          date_width = math.max(date_width, rows.width(e.date))
        end

        -- Group headers are rows no action opens: path_map has no entry for
        -- them. Review rows are file rows, so the builtin previewer reads them.
        -- fzf hands back the row with its colour stripped (--ansi), hence the
        -- map is keyed by the stripped row.
        local display = {} ---@type string[]
        local path_map = {} ---@type table<string, string>
        local prev_type = nil
        for _, e in ipairs(entries) do
          local icon = review_icons[e.subtype] or rows.ICONS.day
          if e.subtype ~= prev_type then
            local group_title = e.subtype:gsub("-", " "):gsub("^%l", string.upper)
            display[#display + 1] = rows.paint("icon", icon) .. " " .. rows.paint("title", group_title)
            prev_type = e.subtype
          end
          local row = rows.file_row({
            icon = icon,
            icon_role = "muted",
            badges = { rows.pad(rows.paint("text", e.date), date_width) },
            path = rows.relative(e.path, engine.vault_path),
          })
          display[#display + 1] = row
          path_map[rows.strip(row)] = e.path
        end

        require("fzf-lua").fzf_exec(display, header.apply(fzf_look.titled("All reviews", {
          cwd = engine.vault_path,
          previewer = "builtin",
          actions = make_file_actions(path_map),
          fzf_opts = speed.fzf_opts(speed.since(started), table.concat(count_texts, " · ")),
        })))
      end)
    end)
  end)
end

-- =============================================================================
-- Setup
-- =============================================================================

--- Called by event_dispatch.lua on FileType markdown.
--- @param ev table autocmd event args
function M.on_ft_markdown(ev)
  -- Daily prev/next
  vim.keymap.set("n", "<leader>v[", function()
    M.daily_prev()
  end, { buffer = ev.buf, desc = "Vault: previous daily log", silent = true })

  vim.keymap.set("n", "<leader>v]", function()
    M.daily_next()
  end, { buffer = ev.buf, desc = "Vault: next daily log", silent = true })

  -- Weekly prev/next
  vim.keymap.set("n", "<leader>v{", function()
    M.weekly_prev()
  end, { buffer = ev.buf, desc = "Vault: previous weekly review", silent = true })

  vim.keymap.set("n", "<leader>v}", function()
    M.weekly_next()
  end, { buffer = ev.buf, desc = "Vault: next weekly review", silent = true })

  -- Calendar
  vim.keymap.set("n", "<leader>vC", function()
    require("andrew.vault.calendar").calendar()
  end, { buffer = ev.buf, desc = "Vault: calendar view", silent = true })

  -- Carry forward tasks
  vim.keymap.set("n", "<leader>vdc", function()
    local daily_log = require("andrew.vault.templates.daily_log")
    daily_log.carry_forward_into_buffer(0)
  end, { buffer = ev.buf, desc = "Vault: carry forward tasks", silent = true })
end

function M.setup()
  -- -------------------------------------------------------------------------
  -- Daily commands
  -- -------------------------------------------------------------------------
  vim.api.nvim_create_user_command("VaultDailyPrev", function()
    M.daily_prev()
  end, { desc = "Navigate to previous daily log" })

  vim.api.nvim_create_user_command("VaultDailyNext", function()
    M.daily_next()
  end, { desc = "Navigate to next daily log" })

  vim.api.nvim_create_user_command("VaultDailyToday", function()
    M.daily_today()
  end, { desc = "Open today's daily log" })

  vim.api.nvim_create_user_command("VaultDailyList", function()
    M.daily_list()
  end, { desc = "List all daily logs" })

  vim.api.nvim_create_user_command("VaultCarryForward", function()
    local daily_log = require("andrew.vault.templates.daily_log")
    daily_log.carry_forward_into_buffer(0)
  end, { desc = "Carry forward incomplete tasks into current daily log" })

  -- -------------------------------------------------------------------------
  -- Weekly review commands
  -- -------------------------------------------------------------------------
  vim.api.nvim_create_user_command("VaultWeeklyList", function()
    M.weekly_list()
  end, { desc = "List all weekly reviews" })

  vim.api.nvim_create_user_command("VaultWeeklyPrev", function()
    M.weekly_prev()
  end, { desc = "Navigate to previous weekly review" })

  vim.api.nvim_create_user_command("VaultWeeklyNext", function()
    M.weekly_next()
  end, { desc = "Navigate to next weekly review" })

  vim.api.nvim_create_user_command("VaultReviewList", function()
    M.review_list()
  end, { desc = "List all reviews (weekly, monthly, quarterly, yearly)" })

  -- -------------------------------------------------------------------------
  -- Calendar command
  -- -------------------------------------------------------------------------
  vim.api.nvim_create_user_command("VaultCalendar", function()
    require("andrew.vault.calendar").calendar()
  end, { desc = "Open calendar view for daily logs" })

  -- -------------------------------------------------------------------------
  -- Global keymaps (find group)
  -- -------------------------------------------------------------------------
  vim.keymap.set("n", "<leader>vfd", function()
    M.daily_list()
  end, { desc = "Find: daily log list", silent = true })

  vim.keymap.set("n", "<leader>vfw", function()
    M.weekly_list()
  end, { desc = "Find: weekly review list", silent = true })

  vim.keymap.set("n", "<leader>vfW", function()
    M.review_list()
  end, { desc = "Find: all reviews list", silent = true })

  -- Daily: today / tomorrow / yesterday (prompt to create if missing)
  vim.keymap.set("n", "<leader>vdt", function()
    open_daily(engine.today())
  end, { desc = "Vault: today's daily log", silent = true })

  vim.keymap.set("n", "<leader>vdT", function()
    open_daily(engine.date_offset_from(engine.today(), 1))
  end, { desc = "Vault: tomorrow's daily log", silent = true })

  vim.keymap.set("n", "<leader>vdy", function()
    open_daily(engine.date_offset_from(engine.today(), -1))
  end, { desc = "Vault: yesterday's daily log", silent = true })

  -- FileType autocmd removed: now dispatched via event_dispatch.lua

  -- Palette registrations
  local palette = require("andrew.vault.command_palette")

  palette.register_command("VaultDailyPrev", "Navigate to previous daily log", "Navigate", M.daily_prev, "<leader>v[")
  palette.register_command("VaultDailyNext", "Navigate to next daily log", "Navigate", M.daily_next, "<leader>v]")
  palette.register_command("VaultDailyToday", "Open today's daily log", "Navigate", M.daily_today)
  -- These three are keymap-only: no :VaultDailyTodayPrompt / :VaultDailyTomorrow
  -- / :VaultDailyYesterday user command exists, so registering them as commands
  -- advertised (and dispatched) a command that would fail. Register the keymaps.
  palette.register_keymap("<leader>vdt", "Open today's daily log (prompt to create)", "Navigate", function()
    open_daily(engine.today())
  end)
  palette.register_keymap("<leader>vdT", "Open tomorrow's daily log (prompt to create)", "Navigate", function()
    open_daily(engine.date_offset_from(engine.today(), 1))
  end)
  palette.register_keymap("<leader>vdy", "Open yesterday's daily log (prompt to create)", "Navigate", function()
    open_daily(engine.date_offset_from(engine.today(), -1))
  end)
  palette.register_command("VaultDailyList", "List all daily logs", "Navigate", M.daily_list, "<leader>vfd")
  palette.register_command("VaultCarryForward", "Carry forward incomplete tasks into current daily log", "Navigate", function()
    require("andrew.vault.templates.daily_log").carry_forward_into_buffer(0)
  end, "<leader>vdc")
  palette.register_command("VaultWeeklyList", "List all weekly reviews", "Navigate", M.weekly_list, "<leader>vfw")
  palette.register_command("VaultWeeklyPrev", "Navigate to previous weekly review", "Navigate", M.weekly_prev, "<leader>v{")
  palette.register_command("VaultWeeklyNext", "Navigate to next weekly review", "Navigate", M.weekly_next, "<leader>v}")
  palette.register_command("VaultReviewList", "List all reviews (weekly, monthly, quarterly, yearly)", "Navigate", M.review_list, "<leader>vfW")
  palette.register_command("VaultCalendar", "Open calendar view for daily logs", "Navigate", function()
    require("andrew.vault.calendar").calendar()
  end, "<leader>vC")
end

return M
