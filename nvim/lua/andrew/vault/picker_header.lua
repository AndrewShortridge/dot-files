--- Key hints for the vault's pickers: a two-line header built from the keys a
--- picker really binds.
---
---   ⏎ open  ^w link  ^a link all  ·  <note>
---   ^s split  ^v vsplit  ^t tab  ^d/^u preview  ⇥ select
---
--- Line 1 is this picker's own keys: what Enter does, then the rest, the
--- destructive ones last and in the error colour, then an optional note.
--- Line 2 is the standard keys (split / vsplit / tab / quickfix), preview
--- paging when there is a preview, and multi-select when `--multi` is on. It is
--- left out when there is nothing to put on it.
---
--- The hints are read from the `actions` table the picker hands fzf-lua, so
--- they cannot drift from the bindings. A label comes from, in order: the
--- action's `header` (fzf-lua's own field; `action()` sets it), a known
--- fzf-lua action, the standard label of a standard key. An action with none of
--- those raises: give it a label with `action()`. `header = false` hides one.
---
--- Pickers: `fzf.fzf_exec(rows, header.apply(opts))`, `opts` complete with
--- `actions`, `fzf_opts` and `previewer`. fzf-lua's built-in pickers:
--- `header.apply(opts, { builtin = "grep" })` also reads fzf-lua's default
--- actions and options for that provider. `apply` sets fzf-lua's `header`
--- option, which replaces fzf-lua's own action header; a `--header` left in
--- `fzf_opts` raises (move its text into `note`).
---
--- Hand-rolled floats: `header.float_lines(items)` gives the same two lines as
--- highlight chunks.

local rows = require("andrew.vault.picker_rows")

local M = {}

local KEY_GAP = "  "
local NOTE_SEPARATOR = "  ·  "

--- Standard keys (line 2) in display order, with their label when the action
--- carries none.
local STANDARD_KEYS = {
  { key = "ctrl-s", label = "split" },
  { key = "ctrl-v", label = "vsplit" },
  { key = "ctrl-t", label = "tab" },
  { key = "alt-q", label = "quickfix" },
  { key = "alt-Q", label = "loclist" },
}

---@type table<string, string>
local STANDARD_LABEL = {}
for _, standard in ipairs(STANDARD_KEYS) do
  STANDARD_LABEL[standard.key] = standard.label
end

--- Actions marked destructive by action(). Weak keys: the tables die with
--- the picker.
---@type table<table, true>
local destructive_actions = setmetatable({}, { __mode = "k" })

---@class VaultPickerActionOptions
---@field destructive? boolean drawn in the error colour, after the other keys
---@field reload? boolean fzf-lua: reload the list after the action
---@field exec_silent? boolean fzf-lua: run without closing the picker
---@field noclose? boolean fzf-lua: keep the picker open

--- An fzf-lua action with its hint label.
---@param fn function
---@param label string
---@param options? VaultPickerActionOptions
---@return table
function M.action(fn, label, options)
  options = options or {}
  local spec = { fn = fn, header = label }
  for _, field in ipairs({ "reload", "exec_silent", "noclose" }) do
    if options[field] ~= nil then
      spec[field] = options[field]
    end
  end
  if options.destructive then
    destructive_actions[spec] = true
  end
  return spec
end

--- `key` (an fzf key like `ctrl-s`, or a Vim key like `<C-s>`) as shown.
---@param key string
---@return string
function M.key_notation(key)
  local special = {
    default = "⏎",
    enter = "⏎",
    ["<CR>"] = "⏎",
    tab = "⇥",
    ["<Tab>"] = "⇥",
    btab = "⇤",
    ["shift-tab"] = "⇤",
    ["<S-Tab>"] = "⇤",
    esc = "esc",
    ["<Esc>"] = "esc",
    space = "␣",
    ["<Space>"] = "␣",
  }
  if special[key] then
    return special[key]
  end
  local inner = key:match("^<(.+)>$")
  if inner then
    local control = inner:match("^[Cc]%-(.+)$")
    if control then
      return "^" .. control:lower()
    end
    local meta = inner:match("^[MmAa]%-(.+)$")
    if meta then
      return "M-" .. meta
    end
    return inner
  end
  local text = key:gsub("^ctrl%-alt%-", "^M-"):gsub("^ctrl%-", "^"):gsub("^alt%-", "M-")
  return text
end

---@return table<function, string>
local function known_action_labels()
  local ok, actions = pcall(require, "fzf-lua.actions")
  if not ok then
    return {}
  end
  local labels = {} ---@type table<function, string>
  ---@param name string
  ---@param label string
  local function add(name, label)
    if type(actions[name]) == "function" then
      labels[actions[name]] = label
    end
  end
  add("file_edit", "open")
  add("file_edit_or_qf", "open")
  add("file_switch_or_edit", "open")
  add("file_split", "split")
  add("file_vsplit", "vsplit")
  add("file_tabedit", "tab")
  add("file_sel_to_qf", "quickfix")
  add("file_sel_to_ll", "loclist")
  add("toggle_ignore", "ignored files")
  add("toggle_hidden", "hidden files")
  add("toggle_follow", "follow links")
  add("grep_lgrep", "fuzzy/regex")
  return labels
end

---@class VaultPickerHint
---@field key string as bound (fzf or Vim notation)
---@field label string
---@field destructive? boolean
---@field secondary? boolean on line 2

--- One hint as painted text.
---@param hint VaultPickerHint
---@return string
local function paint_hint(hint)
  local key = M.key_notation(hint.key)
  if hint.destructive then
    return rows.paint("error", key .. " " .. hint.label)
  end
  return rows.paint("keymap", key) .. " " .. rows.paint(hint.secondary and "muted" or "text", hint.label)
end

---@param hints VaultPickerHint[]
local function sort_primary(hints)
  table.sort(hints, function(a, b)
    local a_default = M.key_notation(a.key) == "⏎"
    local b_default = M.key_notation(b.key) == "⏎"
    if a_default ~= b_default then
      return a_default
    end
    if (a.destructive or false) ~= (b.destructive or false) then
      return not a.destructive
    end
    return M.key_notation(a.key) < M.key_notation(b.key)
  end)
end

---@param hints VaultPickerHint[]
local function sort_secondary(hints)
  ---@type table<string, integer>
  local order = { ["^d/^u"] = #STANDARD_KEYS + 1, ["tab"] = #STANDARD_KEYS + 2 }
  for index, standard in ipairs(STANDARD_KEYS) do
    order[standard.key] = index
  end
  table.sort(hints, function(a, b)
    return (order[a.key] or 99) < (order[b.key] or 99)
  end)
end

--- The hints of an fzf-lua `actions` table.
---@param actions table<string, any>
---@return VaultPickerHint[]
function M.hints_from_actions(actions)
  local labels = known_action_labels()
  local hints = {} ---@type VaultPickerHint[]
  for key, value in pairs(actions or {}) do
    if value then
      local fn = type(value) == "function" and value or (type(value) == "table" and (value.fn or value[1])) or nil
      local header = nil ---@type string|boolean|nil
      if type(value) == "table" then
        header = value.header
      end
      if header ~= false then
        local label = type(header) == "string" and header
          or (fn and labels[fn])
          or STANDARD_LABEL[key]
        if not label then
          error("picker_header: the action on '" .. key .. "' has no label; wrap it with picker_header.action()")
        end
        hints[#hints + 1] = {
          key = key,
          label = label,
          destructive = type(value) == "table" and destructive_actions[value] or nil,
          secondary = STANDARD_LABEL[key] ~= nil,
        }
      end
    end
  end
  return hints
end

---@class VaultPickerHeaderSpec
---@field builtin? string fzf-lua provider name (`grep`, `files`, ...) whose default actions and options also apply
---@field note? string text at the end of line 1 (plain or painted)
---@field extra? VaultPickerHint[] keys bound outside `actions` (e.g. a `--bind`)

--- The header text of a picker (one or two lines joined by "\n").
---@param opts table fzf-lua options of the call
---@param spec? VaultPickerHeaderSpec
---@return string
function M.text(opts, spec)
  spec = spec or {}
  local actions = opts.actions or {}
  local fzf_opts = opts.fzf_opts or {}
  local has_multi = fzf_opts["--multi"] ~= nil and fzf_opts["--multi"] ~= false
  local has_preview = opts.previewer ~= nil
  if spec.builtin then
    local globals = require("fzf-lua.config").globals
    local provider = globals[spec.builtin] or {}
    local base = type(provider._actions) == "function" and provider._actions() or globals.actions.files or {}
    actions = vim.tbl_extend("force", {}, base, provider.actions or {}, actions)
    local provider_fzf_opts = provider.fzf_opts or {}
    if fzf_opts["--multi"] == nil and provider_fzf_opts["--multi"] then
      has_multi = true
    end
    has_preview = true
  end
  if fzf_opts["--no-multi"] ~= nil then
    has_multi = false
  end
  local preview_options = opts.winopts and opts.winopts.preview
  if type(preview_options) == "table" and (preview_options.hidden == true or preview_options.hidden == "hidden") then
    has_preview = false
  end

  local primary = {} ---@type VaultPickerHint[]
  local secondary = {} ---@type VaultPickerHint[]
  for _, hint in ipairs(M.hints_from_actions(actions)) do
    table.insert(hint.secondary and secondary or primary, hint)
  end
  for _, hint in ipairs(spec.extra or {}) do
    table.insert(hint.secondary and secondary or primary, hint)
  end
  if has_preview then
    secondary[#secondary + 1] = { key = "^d/^u", label = "preview", secondary = true }
  end
  if has_multi then
    secondary[#secondary + 1] = { key = "tab", label = "select", secondary = true }
  end
  sort_primary(primary)
  sort_secondary(secondary)

  local first = {} ---@type string[]
  for _, hint in ipairs(primary) do
    first[#first + 1] = paint_hint(hint)
  end
  local line = table.concat(first, KEY_GAP)
  if spec.note and spec.note ~= "" then
    line = line .. (line ~= "" and rows.paint("muted", NOTE_SEPARATOR) or "") .. rows.paint("muted", spec.note)
  end
  local second = {} ---@type string[]
  for _, hint in ipairs(secondary) do
    second[#second + 1] = paint_hint(hint)
  end
  if #second > 0 then
    return line .. "\n" .. table.concat(second, KEY_GAP)
  end
  return line
end

--- `opts` (copied) with its two-line key header set.
---@param opts table fzf-lua options of the call, actions included
---@param spec? VaultPickerHeaderSpec
---@return table
function M.apply(opts, spec)
  if opts.fzf_opts and opts.fzf_opts["--header"] ~= nil then
    error("picker_header.apply: move fzf_opts['--header'] into the spec's `note`")
  end
  local result = vim.tbl_extend("force", {}, opts)
  result.header = M.text(opts, spec)
  return result
end

---@alias VaultPickerChunk { [1]: string, [2]: string }  text, highlight group

--- The two hint lines of a hand-rolled float, as highlight chunks (line 2 is
--- empty when no hint is secondary). Same notation, order and colours as the
--- pickers' header.
---@param hints VaultPickerHint[]
---@param note? string plain text at the end of line 1
---@return VaultPickerChunk[] first
---@return VaultPickerChunk[] second
function M.float_lines(hints, note)
  local primary = {} ---@type VaultPickerHint[]
  local secondary = {} ---@type VaultPickerHint[]
  for _, hint in ipairs(hints) do
    table.insert(hint.secondary and secondary or primary, hint)
  end
  sort_primary(primary)

  ---@param list VaultPickerHint[]
  ---@return VaultPickerChunk[]
  local function chunks_of(list)
    local chunks = {} ---@type VaultPickerChunk[]
    for index, hint in ipairs(list) do
      if index > 1 then
        chunks[#chunks + 1] = { KEY_GAP, "Normal" }
      end
      local key = M.key_notation(hint.key)
      if hint.destructive then
        chunks[#chunks + 1] = { key .. " " .. hint.label, rows.group_for("error") }
      else
        chunks[#chunks + 1] = { key, rows.group_for("keymap") }
        chunks[#chunks + 1] = { " " .. hint.label, rows.group_for(hint.secondary and "muted" or "text") }
      end
    end
    return chunks
  end

  local first = chunks_of(primary)
  if note and note ~= "" then
    first[#first + 1] = { (#first > 0 and NOTE_SEPARATOR or "") .. note, rows.group_for("muted") }
  end
  return first, chunks_of(secondary)
end

--- Chunks as one buffer line: its text and the byte ranges to highlight.
---@param chunks VaultPickerChunk[]
---@return string text
---@return { [1]: integer, [2]: integer, [3]: string }[] highlights start column, end column (0-based, exclusive), group
function M.chunks_to_line(chunks)
  local parts = {} ---@type string[]
  local highlights = {} ---@type { [1]: integer, [2]: integer, [3]: string }[]
  local column = 0
  for _, chunk in ipairs(chunks) do
    parts[#parts + 1] = chunk[1]
    highlights[#highlights + 1] = { column, column + #chunk[1], chunk[2] }
    column = column + #chunk[1]
  end
  return table.concat(parts), highlights
end

return M
