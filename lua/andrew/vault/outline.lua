local M = {}
local fzf_look = require("andrew.utils.fzf_look")
local header = require("andrew.vault.picker_header")
local jump = require("andrew.vault.picker_jump")
local notify = require("andrew.vault.notify")
local pat = require("andrew.vault.patterns")
local rows = require("andrew.vault.picker_rows")
local speed = require("andrew.vault.picker_speed")

--- Indentation per heading level below the first, in display columns.
local INDENT_WIDTH = 2

function M.outline()
  local started = speed.start()
  local buf = vim.api.nvim_get_current_buf()
  local bufname = vim.api.nvim_buf_get_name(buf)
  if bufname == "" then
    notify.no_filename()
    return
  end

  local parser = vim.treesitter.get_parser(buf, "markdown")
  if not parser then
    notify.warn("treesitter markdown parser not available")
    return
  end

  local tree = parser:parse()[1]
  if not tree then return end

  local query = vim.treesitter.query.parse("markdown", "(atx_heading) @heading")

  -- Single pass: bulk fetch all lines, collect headings and the widths the
  -- line-number column is aligned to.
  local all_lines = vim.api.nvim_buf_get_lines(buf, 0, -1, false)
  local headings = {} ---@type { row: integer, level: integer, text: string }[]
  local max_left_width = 0
  local max_lnum = 0

  for _, node in query:iter_captures(tree:root(), buf) do
    local start_row = node:range()
    local row = start_row + 1
    local line = all_lines[row] or ""
    local hashes, text = line:match(pat.HEADING)
    local level = math.min(hashes and #hashes or 1, #rows.HEADING_ICONS)
    text = text or line
    headings[#headings + 1] = { row = row, level = level, text = text }
    max_left_width = math.max(max_left_width, (level - 1) * INDENT_WIDTH + rows.width(text))
    max_lnum = math.max(max_lnum, row)
  end

  if #headings == 0 then
    notify.info("no headings found")
    return
  end

  -- Row: `indent glyph <SEP> path:row:1: heading  row`, the glyph and heading
  -- in the level's colour, the line number right-aligned and muted. The
  -- location is hidden (--with-nth below) and read back by entry_to_file.
  local lnum_width = #tostring(max_lnum)
  local entries = {} ---@type string[]
  for _, heading in ipairs(headings) do
    local indent_width = (heading.level - 1) * INDENT_WIDTH
    local role = "heading" .. heading.level
    entries[#entries + 1] = rows.file_row({
      icon = string.rep(" ", indent_width) .. rows.HEADING_ICONS[heading.level],
      icon_role = role,
      path = bufname,
      line = heading.row,
      text = rows.paint(role, rows.pad(heading.text, max_left_width - indent_width))
        .. "  " .. rows.paint("muted", rows.pad_left(tostring(heading.row), lnum_width)),
    })
  end

  local fzf = require("fzf-lua")
  fzf.fzf_exec(entries, header.apply(fzf_look.titled("Outline", {
    previewer = "builtin",
    fzf_opts = speed.fzf_opts(speed.since(started), nil, {
      ["--no-multi"] = "",
      -- Fields: glyph, path, line, col, text. Show the glyph and the text.
      ["--delimiter"] = "[" .. rows.SEPARATOR .. ":]",
      ["--with-nth"] = "1,5..",
    }),
    actions = jump.actions(buf, function(selected, picker_opts)
      if not selected[1] then
        return nil
      end
      return require("fzf-lua.path").entry_to_file(selected[1], picker_opts).line
    end, { center = true }),
  })))
end

--- Called by event_dispatch.lua on FileType markdown.
--- @param ev table autocmd event args
function M.on_ft_markdown(ev)
  vim.keymap.set("n", "<leader>vfo", function()
    M.outline()
  end, { buffer = ev.buf, desc = "Find: outline", silent = true })
end

function M.setup()
  vim.api.nvim_create_user_command("VaultOutline", function()
    M.outline()
  end, { desc = "Show heading outline for current markdown buffer" })

  -- FileType autocmd removed: now dispatched via event_dispatch.lua

  -- Palette registrations
  local palette = require("andrew.vault.command_palette")

  palette.register_command("VaultOutline", "Show heading outline for current markdown buffer", "Navigate", M.outline, "<leader>vfo")
end

return M
