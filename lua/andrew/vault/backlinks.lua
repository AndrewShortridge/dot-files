local engine = require("andrew.vault.engine")
local wikilinks = require("andrew.vault.wikilinks")
local link_utils = require("andrew.vault.link_utils")
local vault_index = require("andrew.vault.vault_index")
local filter_utils = require("andrew.vault.filter_utils")
local string_intern = require("andrew.vault.string_intern")
local file_cache = require("andrew.vault.file_cache")
local notify = require("andrew.vault.notify")
local pat = require("andrew.vault.patterns")
local rows = require("andrew.vault.picker_rows")
local speed = require("andrew.vault.picker_speed")
local header = require("andrew.vault.picker_header")

local _lowercase_pool = string_intern.new(5000)

local M = {}

--- Get the current file's rel_path in the vault index.
---@return string|nil rel_path
---@return VaultIndex|nil idx
local function current_file_index_info()
  local bufname = vim.api.nvim_buf_get_name(0)
  if bufname == "" then return nil, nil end

  local idx = vault_index.current()
  if not idx or not idx:is_ready() then return nil, nil end

  local entry = idx:get_entry_by_abs(bufname)
  if not entry then return nil, nil end

  return entry.rel_path, idx
end

--- Find lines in pre-read file lines that contain a wikilink to the target name.
---@param lines string[] file lines (already read from disk or cache)
---@param target_name string The note name to search for (case-insensitive)
---@param heading_filter string|nil If set, only match links with this #heading
---@return { lnum: number, text: string }[]
local function find_link_lines_from_cache(lines, target_name, heading_filter)
  local results = {}
  local target_lower = string_intern.intern_lower(_lowercase_pool, target_name)
  local heading_slug = heading_filter and link_utils.heading_to_slug(heading_filter)
  local pattern = link_utils.WIKILINK_PAT

  for lnum, line in ipairs(lines) do
    for inner in line:gmatch(pattern) do
      -- Strip display alias
      local link_path = inner:match("^(.-)%|") or inner
      -- Separate heading/block fragment
      local name_part = string_intern.intern(_lowercase_pool, filter_utils.normalize_link_name(link_path))

      if name_part then
        -- Check if this link targets our note (by basename or full path)
        local name_basename = link_utils.get_tail(name_part)
        local matches = (name_part == target_lower) or (name_basename == target_lower)

        if matches then
          if heading_slug then
            local heading_frag = link_path:match("#(.+)$")
            if heading_frag and link_utils.heading_to_slug(heading_frag) == heading_slug then
              results[#results + 1] = { lnum = lnum, text = line }
            end
          else
            results[#results + 1] = { lnum = lnum, text = line }
          end
        end
      end
    end
  end

  return results
end

--- Find lines in a file that contain a wikilink to the target name.
---@param abs_path string
---@param target_name string The note name to search for (case-insensitive)
---@param heading_filter string|nil If set, only match links with this #heading
---@return { lnum: number, text: string }[]
function M.find_link_lines(abs_path, target_name, heading_filter)
  local lines = file_cache.read(abs_path)
  if not lines then return {} end
  return find_link_lines_from_cache(lines, target_name, heading_filter)
end

--- Batch-read unique source files for a set of inlinks, deduplicating by abs_path.
---@param inlinks table[] array of inlink entries from vault index
---@param idx VaultIndex
---@return table<string, string[]> file_lines_cache mapping abs_path -> lines
local function batch_read_inlink_sources(inlinks, idx)
  local file_lines_cache = {}
  for _, inlink in ipairs(inlinks) do
    local source_rel = inlink.path .. ".md"
    local source_entry = idx:get_entry(source_rel)
    if source_entry and not file_lines_cache[source_entry.abs_path] then
      local lines = file_cache.read(source_entry.abs_path)
      file_lines_cache[source_entry.abs_path] = lines or {}
    end
  end
  return file_lines_cache
end

--- Build picker rows from cached file lines for a set of inlinks: one row per
--- linking line, opening the source note at that line.
---@param inlinks table[] array of inlink entries from vault index
---@param idx VaultIndex
---@param file_lines_cache table<string, string[]>
---@param target_name string
---@param heading_filter string|nil
---@return string[] rows picker_rows.file_row rows (vault-relative paths)
---@return integer note_count notes with at least one row
local function collect_backlink_results(inlinks, idx, file_lines_cache, target_name, heading_filter)
  local results = {}
  local note_count = 0
  for _, inlink in ipairs(inlinks) do
    local source_rel = inlink.path .. ".md"
    local source_entry = idx:get_entry(source_rel)
    if source_entry and file_lines_cache[source_entry.abs_path] then
      local hits = find_link_lines_from_cache(file_lines_cache[source_entry.abs_path], target_name, heading_filter)
      if #hits > 0 then
        note_count = note_count + 1
      end
      for _, hit in ipairs(hits) do
        results[#results + 1] = rows.file_row({
          icon = rows.ICONS.backlink,
          path = source_rel,
          line = hit.lnum,
          text = vim.trim(hit.text),
        })
      end
    end
  end
  return results, note_count
end

--- fzf options of a backlinks picker: `:` splits `icon path:line:col: text`,
--- so matching runs on the linking line only.
local BACKLINK_FZF_OPTS = { ["--delimiter"] = ":", ["--nth"] = "4.." }

--- Info-line summary of a backlinks picker: how many notes its rows come from.
---@param note_count integer
---@return string
local function notes_summary(note_count)
  return "in " .. note_count .. (note_count == 1 and " note" or " notes")
end

local function nearest_heading_above_cursor()
  local row = vim.api.nvim_win_get_cursor(0)[1]
  local lines = vim.api.nvim_buf_get_lines(0, 0, row, false)
  for i = #lines, 1, -1 do
    local heading_text = lines[i]:match(pat.HEADING_TEXT)
    if heading_text then
      return heading_text
    end
  end
  return nil
end

function M.backlinks()
  local started = speed.start()
  local name = engine.current_note_name()
  if not name then
    notify.no_filename()
    return
  end

  -- Try vault index first
  local rel_path, idx = current_file_index_info()
  if rel_path and idx then
    local inlinks = idx:get_inlinks(rel_path)
    if #inlinks == 0 then
      notify.no_backlinks(name)
      return
    end

    local file_lines_cache = batch_read_inlink_sources(inlinks, idx)
    local results, note_count = collect_backlink_results(inlinks, idx, file_lines_cache, name, nil)

    if #results == 0 then
      -- Inlinks exist but couldn't find the actual lines (edge case)
      local file_list = {}
      for _, inlink in ipairs(inlinks) do
        file_list[#file_list + 1] = inlink.path .. ".md"
      end
      table.sort(file_list)
      local file_rows = {}
      for _, source_rel in ipairs(file_list) do
        file_rows[#file_rows + 1] = rows.file_row({ icon = rows.ICONS.backlink, path = source_rel })
      end
      require("fzf-lua").fzf_exec(file_rows, header.apply(engine.vault_fzf_opts(
        "Backlinks to " .. name, {
          fzf_opts = speed.fzf_opts(speed.since(started)),
          previewer = "builtin",
          actions = engine.vault_fzf_actions(),
        }
      )))
      return
    end

    require("fzf-lua").fzf_exec(results, header.apply(engine.vault_fzf_opts(
      "Backlinks to " .. name, {
        fzf_opts = speed.fzf_opts(speed.since(started), notes_summary(note_count), BACKLINK_FZF_OPTS),
        previewer = "builtin",
        actions = engine.vault_fzf_actions(),
      }
    )))
    return
  end

  -- Index not ready
  notify.index_not_ready()
end

function M.heading_backlinks()
  local started = speed.start()
  local name = engine.current_note_name()
  if not name then
    notify.no_filename()
    return
  end

  local heading = nearest_heading_above_cursor()
  if not heading then
    notify.info("no heading above cursor, falling back to regular backlinks")
    M.backlinks()
    return
  end

  -- Try vault index first
  local rel_path, idx = current_file_index_info()
  if rel_path and idx then
    local inlinks = idx:get_inlinks(rel_path)
    if #inlinks == 0 then
      notify.no_backlinks(name, heading)
      return
    end

    local file_lines_cache = batch_read_inlink_sources(inlinks, idx)
    local results, note_count = collect_backlink_results(inlinks, idx, file_lines_cache, name, heading)

    if #results == 0 then
      notify.info("no heading backlinks found for " .. name .. "#" .. heading)
      return
    end

    require("fzf-lua").fzf_exec(results, header.apply(engine.vault_fzf_opts(
      "Heading backlinks to " .. name .. "#" .. heading, {
        fzf_opts = speed.fzf_opts(speed.since(started), notes_summary(note_count), BACKLINK_FZF_OPTS),
        previewer = "builtin",
        actions = engine.vault_fzf_actions(),
      }
    )))
    return
  end

  -- Index not ready
  notify.index_not_ready()
end

--- Glyph and role of a forward link's target kind.
---@param kind "note"|"attachment"|"image"|"missing"
---@return string glyph
---@return string role
local function forward_target_badge(kind)
  if kind == "missing" then
    return rows.ICONS.missing, "link_broken"
  end
  return rows.ICONS[kind], "icon"
end

function M.forwardlinks()
  local started = speed.start()
  local lines = vim.api.nvim_buf_get_lines(0, 0, -1, false)
  local seen = {}
  ---@type { path: string, kind: "note"|"attachment"|"image"|"missing", line_text: string }[]
  local links = {}
  local embed_images = require("andrew.vault.embed_images")

  for _, line in ipairs(lines) do
    for link in line:gmatch(pat.LINK_TARGETS_SIMPLE) do
      -- Strip trailing backslash from \| escape used in markdown tables
      local trimmed = vim.trim(link:gsub("\\$", ""))
      if trimmed ~= "" and not seen[trimmed] then
        seen[trimmed] = true
        local path = wikilinks.resolve_link(trimmed)
        local target_path ---@type string
        local kind ---@type "note"|"attachment"|"image"|"missing"
        if path then
          target_path = path:sub(#engine.vault_path + 2)
          if target_path:match("%.md$") then
            kind = "note"
          elseif embed_images.is_image_embed(target_path) then
            kind = "image"
          else
            kind = "attachment"
          end
        elseif embed_images.is_image_embed(trimmed) then
          -- ![[diagram.png]] is an attachment embed, not a note link: listing
          -- it as "diagram.png.md" invented a note that does not exist.
          target_path, kind = trimmed, "image"
        else
          target_path, kind = trimmed .. ".md", "missing"
        end
        links[#links + 1] = { path = target_path, kind = kind, line_text = vim.trim(line) }
      end
    end
  end

  if #links == 0 then
    notify.info("no wikilinks found in current buffer")
    return
  end

  table.sort(links, function(a, b) return a.path < b.path end)

  local link_rows = {}
  for _, target in ipairs(links) do
    local glyph, role = forward_target_badge(target.kind)
    link_rows[#link_rows + 1] = rows.file_row({
      icon = rows.ICONS.forwardlink,
      badges = { rows.paint(role, glyph) },
      path = target.path,
      text = target.line_text,
    })
  end

  require("fzf-lua").fzf_exec(link_rows, header.apply(engine.vault_fzf_opts("Forward links", {
    fzf_opts = speed.fzf_opts(speed.since(started)),
    previewer = "builtin",
    actions = engine.vault_fzf_actions(),
  })))
end

--- Called by event_dispatch.lua on FileType markdown.
--- @param ev table autocmd event args
function M.on_ft_markdown(ev)
  vim.keymap.set("n", "<leader>vfb", function()
    M.backlinks()
  end, { buffer = ev.buf, desc = "Find: backlinks", silent = true })

  vim.keymap.set("n", "<leader>vfl", function()
    M.forwardlinks()
  end, { buffer = ev.buf, desc = "Find: forward links", silent = true })

  vim.keymap.set("n", "<leader>vfh", function()
    M.heading_backlinks()
  end, { buffer = ev.buf, desc = "Find: heading backlinks", silent = true })
end

function M.setup()
  local palette = require("andrew.vault.command_palette")

  vim.api.nvim_create_user_command("VaultBacklinks", function()
    M.backlinks()
  end, { desc = "Show notes linking to current note" })

  vim.api.nvim_create_user_command("VaultForwardlinks", function()
    M.forwardlinks()
  end, { desc = "List wikilinks in current note" })

  -- FileType autocmd removed: now dispatched via event_dispatch.lua

  -- Palette registrations
  palette.register_command("VaultBacklinks", "Show notes linking to current note", "Links", M.backlinks, "<leader>vfb")
  palette.register_command("VaultForwardlinks", "List wikilinks in current note", "Links", M.forwardlinks, "<leader>vfl")
  palette.register_keymap("<leader>vfh", "Find: heading backlinks", "Links", M.heading_backlinks, true)
end

-- Expose cache-aware variant for sidebar_backlinks and other consumers
M.find_link_lines_from_cache = find_link_lines_from_cache
M.batch_read_inlink_sources = batch_read_inlink_sources

return M
