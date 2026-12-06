local engine = require("andrew.vault.engine")
local wrapper = require("andrew.vault.unlinked.wrapper")
local header = require("andrew.vault.picker_header")
local jump = require("andrew.vault.picker_jump")
local notify = require("andrew.vault.notify")
local utils = require("andrew.vault.unlinked.utils")
local rows = require("andrew.vault.picker_rows")
local speed = require("andrew.vault.picker_speed")
local fzf = require("fzf-lua")
local fzf_look = require("andrew.utils.fzf_look")

local M = {}

local function notify_wrapped(count, with_wikilinks)
  if count == 0 then return end
  local msg = "wrapped " .. count .. " mention(s)"
  if with_wikilinks then
    msg = msg .. " in [[wikilinks]]"
  end
  notify.info(msg)
end

--- `text` trimmed, with the bytes `match_start`..`match_end` painted as the
--- accent.
---@param text string
---@param match_start integer|nil 1-based byte where the mention starts
---@param match_end integer|nil 1-based byte where it ends
---@return string
local function paint_mention(text, match_start, match_end)
  if not match_start or not match_end then
    return vim.trim(text)
  end
  local before = text:sub(1, match_start - 1):gsub("^%s+", "")
  local after = text:sub(match_end + 1):gsub("%s+$", "")
  return before .. rows.paint("accent", text:sub(match_start, match_end)) .. after
end

--- The key a vault row's location reads back as through fzf-lua's entry
--- parser: `rel_path:line:col`.
---@param rel_path string
---@param line integer
---@param col integer
---@return string
local function location_key(rel_path, line, col)
  return rel_path .. ":" .. line .. ":" .. col
end

--- Build picker rows and a lookup map from vault scan results.
--- Each row is a picker_rows.file_row (mention glyph, vault-relative location,
--- the line with the mention painted); `entry_map` maps a row's location key
--- to the results at that location.
---@param results table[]
---@param opts? { sort?: boolean }
---@return string[] entries, table<string, table[]> entry_map
function M.build_vault_entries(results, opts)
  opts = opts or {}
  local sorted = results
  if opts.sort ~= false then
    sorted = vim.list_extend({}, results)
    table.sort(sorted, function(a, b)
      if a.file ~= b.file then return a.file < b.file end
      if a.line ~= b.line then return a.line < b.line end
      return a.col < b.col
    end)
  end
  local entries = {} ---@type string[]
  local entry_map = {} ---@type table<string, table[]>
  for _, r in ipairs(sorted) do
    local rel = rows.relative(r.file, engine.vault_path)
    local match_start, match_end
    if r.match then
      match_start, match_end = utils.find_name_at_col(r.text:lower(), r.match:lower(), r.col)
    end
    entries[#entries + 1] = rows.file_row({
      icon = rows.ICONS.mention,
      path = rel,
      line = r.line,
      col = r.col,
      text = paint_mention(r.text, match_start, match_end),
    })
    local key = location_key(rel, r.line, r.col)
    entry_map[key] = entry_map[key] or {}
    table.insert(entry_map[key], r)
  end
  return entries, entry_map
end

--- Collect the results behind the selected vault rows, optionally filtered.
---@param selected string[]
---@param entry_map table<string, table[]>
---@param filter_fn? fun(item: table): boolean
---@return table[]
local function collect_selected(selected, entry_map, filter_fn)
  if not selected or #selected == 0 then return {} end
  local entry_to_file = require("fzf-lua.path").entry_to_file
  local items = {}
  local seen = {} ---@type table<table, boolean>
  for _, sel in ipairs(selected) do
    local location = entry_to_file(sel, {})
    for _, item in ipairs(entry_map[location_key(location.path or "", location.line, location.col)] or {}) do
      if not seen[item] and (not filter_fn or filter_fn(item)) then
        seen[item] = true
        items[#items + 1] = item
      end
    end
  end
  return items
end

--- Open a vault-wide fzf picker for unlinked mentions.
--- Deduplicates the common vault picker pattern shared by autolink_vault,
--- unlinked_mentions, and vault_unlinked_mentions.
---@param entries string[]
---@param entry_map table<string, table[]>
---@param opts { label: string, started: integer, multi?: boolean, all_results?: table[], with_wikilinks?: boolean } `started`: picker_speed.start() mark of the request, before its scan
function M.open_vault_picker(entries, entry_map, opts)
  local note_files = {} ---@type table<string, true>
  for _, results in pairs(entry_map) do
    for _, result in ipairs(results) do
      note_files[result.file] = true
    end
  end
  local note_count = vim.tbl_count(note_files)

  -- `:` splits `icon path:line:col: text`: match on the line text only.
  local fzf_opts = {
    ["--no-sort"] = "",
    ["--delimiter"] = ":",
    ["--nth"] = "4..",
  }
  if opts.multi then
    fzf_opts["--multi"] = ""
  end

  local actions = vim.tbl_extend("force", engine.vault_fzf_actions(), {
    ["default"] = header.action(function(selected)
      local items = collect_selected(selected, entry_map)
      if #items == 0 then return end
      vim.cmd("edit " .. vim.fn.fnameescape(items[1].file))
      vim.api.nvim_win_set_cursor(0, { items[1].line, items[1].col - 1 })
      vim.cmd("normal! zz")
    end, "open"),
    ["ctrl-w"] = header.action(function(selected)
      local to_wrap = collect_selected(selected, entry_map, function(r) return r.match end)
      if #to_wrap == 0 then return end
      local wrapped = wrapper.apply_file_wraps_bottom_up(to_wrap, wrapper.wrap_in_wikilink)
      notify_wrapped(wrapped, opts.with_wikilinks)
    end, "link"),
  })

  if opts.all_results then
    actions["ctrl-a"] = header.action(function()
      local wrapped = wrapper.apply_file_wraps_bottom_up(opts.all_results, wrapper.wrap_in_wikilink)
      notify_wrapped(wrapped, opts.with_wikilinks)
    end, "link all", { destructive = true })
  end

  fzf.fzf_exec(entries, header.apply(fzf_look.titled(opts.label, {
    previewer = "builtin",
    cwd = engine.vault_path,
    fzf_opts = speed.fzf_opts(
      speed.since(opts.started),
      "in " .. note_count .. (note_count == 1 and " note" or " notes"),
      fzf_opts
    ),
    actions = actions,
  })))
end

--- Open a buffer-level fzf picker for auto-linking. Rows are keyed by their
--- index in `buffer_matches`.
---@param bufnr number
---@param buffer_matches table[]
---@param started integer picker_speed.start() mark of the request, before its scan
function M.open_buffer_picker(bufnr, buffer_matches, started)
  local lnum_width = 0
  for _, m in ipairs(buffer_matches) do
    lnum_width = math.max(lnum_width, #tostring(m.row + 1))
  end

  local cells = {} ---@type VaultPickerCell[][]
  for index, m in ipairs(buffer_matches) do
    local line = vim.api.nvim_buf_get_lines(bufnr, m.row, m.row + 1, false)[1] or m.text
    local context = paint_mention(line, m.start_col + 1, m.end_col)
    local link = rows.paint("muted", rows.ICONS.link .. " " .. wrapper.build_wikilink_text(m.text))
    cells[index] = {
      { rows.ICONS.mention, "icon" },
      { rows.pad_left(tostring(m.row + 1), lnum_width), "line_nr" },
      context .. "  " .. link,
    }
  end
  local entries = {} ---@type string[]
  for index, line in ipairs(rows.columns(cells)) do
    entries[index] = rows.keyed(index, line)
  end

  --- The matches behind the selected rows.
  ---@param selected string[]|nil
  ---@return table[]
  local function selected_matches(selected)
    local items = {}
    for _, sel in ipairs(selected or {}) do
      local item = buffer_matches[tonumber(rows.key_of(sel))]
      if item then
        items[#items + 1] = item
      end
    end
    return items
  end

  --- The place of the first selected match (picker_jump locate).
  ---@param selected string[]
  ---@return integer|nil line
  ---@return integer|nil column
  local function match_location(selected)
    local item = selected_matches(selected)[1]
    if not item then return nil end
    return item.row + 1, item.start_col
  end

  fzf.fzf_exec(entries, header.apply(fzf_look.titled("Auto-link buffer (" .. #buffer_matches .. " mentions)", {
    fzf_opts = speed.fzf_opts(speed.since(started), nil, rows.keyed_fzf_opts({ ["--multi"] = "" })),
    actions = vim.tbl_extend("force", jump.actions(bufnr, match_location, { center = true }), {
      ["ctrl-w"] = header.action(function(selected)
        local to_wrap = selected_matches(selected)
        if #to_wrap == 0 then return end
        local wrapped = wrapper.apply_buffer_wraps_bottom_up(bufnr, to_wrap, wrapper.build_wikilink_text)
        notify_wrapped(wrapped, true)
      end, "link"),
      ["ctrl-a"] = header.action(function()
        local wrapped = wrapper.apply_buffer_wraps_bottom_up(bufnr, buffer_matches, wrapper.build_wikilink_text)
        notify_wrapped(wrapped, true)
      end, "link all", { destructive = true }),
    }),
  })))
end

return M
