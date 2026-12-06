--- Rows for the vault's fzf-lua pickers: one grammar, one icon set, one palette.
---
--- Every vault picker builds its list as strings handed to `fzf.fzf_exec`. This
--- module is the one place those strings get their look:
---
---   * ICONS / HEADING_ICONS / TASK_ICONS / CATEGORY_ICONS -- Nerd Font glyphs,
---     written as `\u{...}` escapes. Plane-15 (nf-md-*) only: BMP private-use
---     glyphs get stripped when a source file is written by some tools, which
---     leaves an empty column (see tests/devicons_font_coverage_spec.lua).
---   * paint(role, text) -- colour from a highlight GROUP, read live, so rows
---     follow the colour scheme (onedark, soft-paper) instead of the terminal's
---     16-colour palette. Foreground, bold and italic only: a background would
---     draw a block behind the text in fzf's list.
---   * file_row{...} -- a row fzf-lua can open: decorations, then
---     `SEPARATOR`, then `path[:line:col:] [text]`. fzf-lua's
---     `path.entry_to_file` strips ANSI and skips everything before the
---     separator, so its file actions and builtin previewer read these rows
---     unchanged. The separator is fzf-lua's own (`utils.nbsp`, U+2002).
---   * keyed(key, display) / key_of(line) / keyed_fzf_opts() -- rows that are
---     not files carry a hidden key in a tab-separated first field, hidden with
---     `--with-nth 2..`, so an action finds its item without re-parsing the
---     display text.
---   * width / pad / pad_left / truncate / columns -- alignment by DISPLAY
---     width, ANSI-blind, so glyphs and colour do not skew columns.
---
--- Pickers must pass `["--ansi"]` (fzf-lua's default `fzf_opts` already do).

local M = {}

--- fzf-lua's `utils.nbsp`: separates a row's decorations from its location.
M.SEPARATOR = "\u{2002}"

--- Field delimiter of keyed rows.
M.KEY_DELIMITER = "\t"

local RESET = "\27[0m"
local ANSI_PATTERN = "\27%[[%d;]*m"

-- =============================================================================
-- Icons (nf-md-*, all Plane 15)
-- =============================================================================

M.ICONS = {
  note = "\u{F09EE}", -- file_document_outline
  attachment = "\u{F03E2}", -- paperclip
  image = "\u{F0976}", -- image_outline
  missing = "\u{F1036}", -- file_question_outline: a link target that does not exist
  link = "\u{F0339}", -- link_variant
  link_broken = "\u{F0338}", -- link_off
  backlink = "\u{F0731}", -- arrow_left_bold
  forwardlink = "\u{F0734}", -- arrow_right_bold
  mention = "\u{F033A}", -- link_variant_off: text that names a note without linking it
  tag = "\u{F0423}", -- pound
  collapsed = "\u{F0142}", -- chevron_right
  expanded = "\u{F0140}", -- chevron_down
  heading = "\u{F0274}", -- format_header_pound
  footnote = "\u{F1022}", -- comment_quote_outline
  overdue = "\u{F0A31}", -- calendar_alert
  due_today = "\u{F00F6}", -- calendar_today
  scheduled = "\u{F00F0}", -- calendar_clock
  day = "\u{F0B67}", -- calendar_outline
  week = "\u{F0A33}", -- calendar_week
  month = "\u{F0E17}", -- calendar_month
  priority = "\u{F023B}", -- flag
  pin = "\u{F0403}", -- pin
  recent = "\u{F02DA}", -- history
  frequent = "\u{F0238}", -- fire
  project = "\u{F0814}", -- briefcase_outline
  dashboard = "\u{F0A1D}", -- view_dashboard_outline
  area = "\u{F0256}", -- folder_outline
  domain = "\u{F199C}", -- sitemap_outline
  folder = "\u{F0256}", -- folder_outline
  search = "\u{F0349}", -- magnify
  search_advanced = "\u{F13B8}", -- text_search
  saved_search = "\u{F0818}", -- content_save_outline
  history = "\u{F02DA}", -- history
  filter = "\u{F0233}", -- filter_outline
  preset = "\u{F0236}", -- filter_variant
  delete = "\u{F09E7}", -- delete_outline
  fix = "\u{F0068}", -- auto_fix
  suggestion = "\u{F0336}", -- lightbulb_outline
  error = "\u{F05D6}", -- alert_circle_outline
  warn = "\u{F002A}", -- alert_outline
  info = "\u{F02FD}", -- information_outline
  ok = "\u{F05E1}", -- check_circle_outline
  command = "\u{F097B}", -- keyboard_outline
  template = "\u{F0DC9}", -- file_document_edit_outline
  option = "\u{F09DF}", -- circle_small
}

--- Markdown heading level -> glyph (format_header_1 .. format_header_6).
M.HEADING_ICONS = {
  "\u{F026B}",
  "\u{F026C}",
  "\u{F026D}",
  "\u{F026E}",
  "\u{F026F}",
  "\u{F0270}",
}

--- Task checkbox mark -> glyph. Unknown marks fall back to the open box.
M.TASK_ICONS = {
  [" "] = "\u{F0131}", -- checkbox_blank_outline
  ["x"] = "\u{F0135}", -- checkbox_marked_outline
  ["X"] = "\u{F0135}",
  ["/"] = "\u{F0996}", -- progress_clock
  ["-"] = "\u{F0158}", -- close_box_outline
  [">"] = "\u{F0736}", -- arrow_right_bold_box_outline
}

--- Task checkbox mark -> role. Unknown marks fall back to `task_open`.
M.TASK_ROLES = {
  [" "] = "task_open",
  ["x"] = "ok",
  ["X"] = "ok",
  ["/"] = "warn",
  ["-"] = "muted",
  [">"] = "info",
}

--- Command palette category -> glyph.
M.CATEGORY_ICONS = {
  Search = "\u{F0349}", -- magnify
  Navigate = "\u{F01A4}", -- crosshairs_gps
  Edit = "\u{F0CB6}", -- pencil_outline
  Tasks = "\u{F0756}", -- format_list_checks
  Graph = "\u{F104A}", -- graph_outline
  Tags = "\u{F0423}", -- pound
  Links = "\u{F0339}", -- link_variant
  Templates = "\u{F0DC9}", -- file_document_edit_outline
  Embed = "\u{F0A66}", -- puzzle_outline
  Export = "\u{F0207}", -- export
  Sidebar = "\u{F10AB}", -- dock_right
  Meta = "\u{F08BB}", -- cog_outline
  Index = "\u{F1632}", -- database_outline
  Debug = "\u{F0A30}", -- bug_outline
}

---@param status string|nil task checkbox mark
---@return string glyph
---@return string role
function M.task_icon(status)
  return M.TASK_ICONS[status or " "] or M.TASK_ICONS[" "], M.TASK_ROLES[status or " "] or "task_open"
end

-- =============================================================================
-- Colour
-- =============================================================================

--- Role -> highlight groups, first one that has a colour wins. A name that is
--- not a role is taken as a highlight group itself.
---@type table<string, string[]>
M.ROLES = {
  dir = { "FzfLuaDirPart", "Comment" },
  file = { "FzfLuaFilePart", "Normal" },
  line_nr = { "FzfLuaPathLineNr", "LineNr" },
  col_nr = { "FzfLuaPathColNr", "LineNr" },
  text = { "Normal" },
  muted = { "Comment" },
  accent = { "Special" },
  title = { "Title" },
  keymap = { "FzfLuaHeaderBind", "Special" },
  command = { "Function" },
  icon = { "Special" },
  tag = { "VaultTag", "Special" },
  link = { "VaultWikiLinkValid", "Underlined" },
  link_broken = { "VaultWikiLinkBroken", "DiagnosticError" },
  task_open = { "Normal" },
  error = { "DiagnosticError" },
  warn = { "DiagnosticWarn" },
  info = { "DiagnosticInfo" },
  hint = { "DiagnosticHint" },
  ok = { "DiagnosticOk" },
  heading1 = { "@markup.heading.1.markdown", "Title" },
  heading2 = { "@markup.heading.2.markdown", "Title" },
  heading3 = { "@markup.heading.3.markdown", "Title" },
  heading4 = { "@markup.heading.4.markdown", "Title" },
  heading5 = { "@markup.heading.5.markdown", "Title" },
  heading6 = { "@markup.heading.6.markdown", "Title" },
}

---@type table<string, string|false>  role or group -> escape sequence (false: none)
local escape_cache = {}
local is_cache_watched = false

--- The escape sequence for one highlight group, or nil when it has no
--- foreground, bold or italic.
---@param group string
---@return string|nil
local function escape_for_group(group)
  local ok, definition = pcall(vim.api.nvim_get_hl, 0, { name = group, link = false })
  if not ok or type(definition) ~= "table" then
    return nil
  end
  local codes = {} ---@type string[]
  if definition.bold then
    codes[#codes + 1] = "1"
  end
  if definition.italic then
    codes[#codes + 1] = "3"
  end
  local foreground = definition.fg
  if type(foreground) == "number" then
    codes[#codes + 1] = string.format(
      "38;2;%d;%d;%d",
      math.floor(foreground / 65536) % 256,
      math.floor(foreground / 256) % 256,
      foreground % 256
    )
  end
  if #codes == 0 then
    return nil
  end
  return "\27[" .. table.concat(codes, ";") .. "m"
end

---@param role string
---@return string|false
local function resolve_escape(role)
  local cached = escape_cache[role]
  if cached ~= nil then
    return cached
  end
  if not is_cache_watched then
    is_cache_watched = true
    vim.api.nvim_create_autocmd("ColorScheme", {
      group = vim.api.nvim_create_augroup("VaultPickerRows", { clear = true }),
      desc = "Vault picker rows: forget colours of the previous colour scheme",
      callback = function()
        escape_cache = {}
      end,
    })
  end
  local escape = false ---@type string|false
  for _, group in ipairs(M.ROLES[role] or { role }) do
    local found = escape_for_group(group)
    if found then
      escape = found
      break
    end
  end
  escape_cache[role] = escape
  return escape
end

--- The highlight group `role` resolves to (the first of its chain that has a
--- colour), for text drawn in a buffer rather than painted with ANSI. Falls
--- back to the last group of the chain. Not cached: read at draw time.
---@param role string
---@return string
function M.group_for(role)
  local chain = M.ROLES[role] or { role }
  for _, group in ipairs(chain) do
    if escape_for_group(group) then
      return group
    end
  end
  return chain[#chain]
end

--- `text` coloured as `role` (a key of ROLES, or a highlight group name).
--- Text comes back unchanged when the role resolves to no colour.
---@param role string|nil
---@param text string|number|nil
---@return string
function M.paint(role, text)
  if text == nil then
    return ""
  end
  text = tostring(text)
  if text == "" or not role then
    return text
  end
  local escape = resolve_escape(role)
  if not escape then
    return text
  end
  return escape .. text .. RESET
end

--- `text` without ANSI colour sequences.
---@param text string
---@return string
function M.strip(text)
  return (text:gsub(ANSI_PATTERN, ""))
end

-- =============================================================================
-- Width and alignment
-- =============================================================================

--- Display width of `text`, ignoring ANSI sequences.
---@param text string
---@return integer
function M.width(text)
  return vim.api.nvim_strwidth(M.strip(text))
end

--- `text` padded on the right to `width` display columns (never cut).
---@param text string
---@param width integer
---@return string
function M.pad(text, width)
  local missing = width - M.width(text)
  return missing > 0 and text .. string.rep(" ", missing) or text
end

--- `text` padded on the left to `width` display columns (never cut).
---@param text string
---@param width integer
---@return string
function M.pad_left(text, width)
  local missing = width - M.width(text)
  return missing > 0 and string.rep(" ", missing) .. text or text
end

--- Plain `text` cut to at most `max_width` display columns, ending in "…" when
--- cut. Not for painted text: cut it before painting.
---@param text string
---@param max_width integer
---@return string
function M.truncate(text, max_width)
  if vim.api.nvim_strwidth(text) <= max_width then
    return text
  end
  if max_width <= 0 then
    return ""
  end
  local parts = {} ---@type string[]
  local used = 0
  for character in text:gmatch("[%z\1-\127\194-\244][\128-\191]*") do
    local character_width = vim.api.nvim_strwidth(character)
    if used + character_width > max_width - 1 then
      break
    end
    parts[#parts + 1] = character
    used = used + character_width
  end
  return table.concat(parts) .. "…"
end

---@alias VaultPickerCell string|{ [1]: string, [2]: string? }  plain text, or { text, role }

--- Rows of cells laid out as aligned columns: each column but the last is
--- padded to its widest cell, columns are joined by `gap` (default two spaces).
--- Cell text is measured unpainted, then painted with its role.
---@param rows VaultPickerCell[][]
---@param gap? string
---@return string[]
function M.columns(rows, gap)
  gap = gap or "  "
  local widths = {} ---@type integer[]
  for _, row in ipairs(rows) do
    for index, cell in ipairs(row) do
      local text = type(cell) == "table" and cell[1] or cell --[[@as string]]
      widths[index] = math.max(widths[index] or 0, vim.api.nvim_strwidth(text))
    end
  end
  local lines = {} ---@type string[]
  for row_index, row in ipairs(rows) do
    local parts = {} ---@type string[]
    for index, cell in ipairs(row) do
      local text ---@type string
      local role ---@type string?
      if type(cell) == "table" then
        text, role = cell[1], cell[2]
      else
        text = cell
      end
      local painted = M.paint(role, text)
      if index < #row then
        painted = painted .. string.rep(" ", widths[index] - vim.api.nvim_strwidth(text))
      end
      parts[#parts + 1] = painted
    end
    lines[row_index] = table.concat(parts, gap)
  end
  return lines
end

-- =============================================================================
-- File rows
-- =============================================================================

--- `path` relative to `root` when it lies under it, else unchanged.
---@param path string
---@param root string|nil
---@return string
function M.relative(path, root)
  if not root or root == "" then
    return path
  end
  local prefix = root:sub(-1) == "/" and root or root .. "/"
  if path:sub(1, #prefix) == prefix then
    return path:sub(#prefix + 1)
  end
  return path
end

--- A painted location: directory dimmed, file name plain, then
--- `:line:col:` when `line` is given. Reads back as `dir/file[:line:col:]`.
---@param path string
---@param line? integer
---@param col? integer
---@return string
function M.location(path, line, col)
  local directory, file = path:match("^(.*/)([^/]*)$")
  local painted = directory and (M.paint("dir", directory) .. M.paint("file", file)) or M.paint("file", path)
  if line then
    painted = painted .. ":" .. M.paint("line_nr", line) .. ":" .. M.paint("col_nr", col or 1) .. ":"
  end
  return painted
end

---@class VaultPickerFileRow
---@field icon string glyph, usually from ICONS
---@field icon_role? string role of the glyph (default "icon")
---@field badges? string[] painted segments between the glyph and the location. fzf-lua's parser reads `[digits]` there as a buffer number and `x:12:` as a path with a line, so a badge must contain neither
---@field path string vault-relative path (the picker's `cwd` resolves it) or absolute
---@field line? integer 1-based line to jump to
---@field col? integer 1-based column (default 1 when `line` is given)
---@field text? string plain text after the location; implies line 1 if `line` is nil
---@field text_role? string role of `text` (default: none)

--- One row fzf-lua's file actions and builtin previewer can open.
---@param row VaultPickerFileRow
---@return string
function M.file_row(row)
  local decorations = { M.paint(row.icon_role or "icon", row.icon) } ---@type string[]
  for _, badge in ipairs(row.badges or {}) do
    decorations[#decorations + 1] = badge
  end
  local line = row.line
  if row.text and not line then
    line = 1
  end
  local result = table.concat(decorations, " ") .. M.SEPARATOR .. M.location(row.path, line, row.col)
  if row.text and row.text ~= "" then
    result = result .. " " .. M.paint(row.text_role, row.text)
  end
  return result
end

-- =============================================================================
-- Keyed rows (not files)
-- =============================================================================

--- A row with a hidden `key` field. `key` must not contain a tab.
---@param key string|integer
---@param display string
---@return string
function M.keyed(key, display)
  return tostring(key) .. M.KEY_DELIMITER .. display
end

--- The key of a row built by keyed() (nil for a nil row).
---@param line string|nil
---@return string|nil
function M.key_of(line)
  if not line then
    return nil
  end
  return M.strip(line):match("^([^\t]*)")
end

--- fzf options that hide the key field of keyed() rows, merged over `extra`.
---@param extra? table<string, string|boolean>
---@return table<string, string|boolean>
function M.keyed_fzf_opts(extra)
  local options = vim.deepcopy(extra or {})
  options["--delimiter"] = M.KEY_DELIMITER
  options["--with-nth"] = "2.."
  return options
end

return M
