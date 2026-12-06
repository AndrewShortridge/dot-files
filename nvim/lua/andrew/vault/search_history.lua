--- Search history with frecency ranking.
---
--- Persists query history to .vault-search-history.json with timestamps.
--- Reuses the frecency.lua scoring algorithm to rank queries by recency
--- and frequency of use.

local engine = require("andrew.vault.engine")
local config = require("andrew.vault.config")
local frecency = require("andrew.vault.frecency")
local notify = require("andrew.vault.notify")
local fzf_look = require("andrew.utils.fzf_look")
local rows = require("andrew.vault.picker_rows")
local speed = require("andrew.vault.picker_speed")
local header = require("andrew.vault.picker_header")

local M = {}

--- Maximum timestamps stored per query entry.
local MAX_TIMESTAMPS = 10

local store = engine.json_store(".vault-search-history.json")

---@return table<string, {timestamps: number[], type?: string}>
local function load_db()
  return store.cached_load()
end

---@param db table
local function save_db(db)
  store.cached_save(db)
end

--- Compute frecency score for a history entry.
--- Delegates to frecency.lua (shared scoring algorithm).
---@param entry {timestamps: number[]}
---@param now? number
---@return number
function M.score(entry, now)
  return frecency.score(entry, now)
end

--- Record a query execution.
---@param query string the raw query text
---@param search_type? string "advanced"|"grep"|"type"
function M.record(query, search_type)
  if not query or query == "" then return end
  local hist = config.search.history
  if hist.enabled == false then return end

  local max_entries = hist.max_entries

  local db = load_db()
  local entry = db[query] or { timestamps = {} }
  local ts = entry.timestamps or {}

  -- Debounce: skip if same query was recorded < 5 seconds ago
  if #ts > 0 and (os.time() - ts[1]) < 5 then return end

  table.insert(ts, 1, os.time())
  while #ts > MAX_TIMESTAMPS do
    table.remove(ts)
  end
  entry.timestamps = ts
  if search_type then entry.type = search_type end
  db[query] = entry

  -- Prune oldest entries if exceeding max size
  local count = vim.tbl_count(db)
  if count > max_entries then
    local all = {}
    local now = os.time()
    for q, e in pairs(db) do
      all[#all + 1] = { query = q, score = M.score(e, now) }
    end
    table.sort(all, function(a, b) return a.score > b.score end)
    -- Remove bottom 10%
    local cutoff = math.floor(max_entries * 0.9)
    for i = cutoff + 1, #all do
      db[all[i].query] = nil
    end
  end

  save_db(db)
end

--- Get all history entries sorted by frecency score (highest first).
---@return {query: string, score: number, type?: string}[]
function M.ranked()
  local db = load_db()
  local now = os.time()
  local scored = {}
  for query, entry in pairs(db) do
    scored[#scored + 1] = {
      query = query,
      score = M.score(entry, now),
      type = entry.type,
    }
  end
  table.sort(scored, function(a, b) return a.score > b.score end)
  return scored
end

--- Glyph of a history entry's search type: advanced queries apart from greps.
---@param search_type string|nil "advanced"|"grep"|"type"
---@return string
function M.type_icon(search_type)
  return search_type == "advanced" and rows.ICONS.search_advanced or rows.ICONS.search
end

--- Open fzf picker with search history sorted by frecency.
--- Selecting an entry re-executes the query.
function M.pick()
  local started = speed.start()
  local ranked = M.ranked()
  if #ranked == 0 then
    notify.no_search_history()
    return
  end

  --- The picker rows of `ranked`, keyed by their index in it.
  ---@return string[]
  local function history_rows()
    local entries = {} ---@type string[]
    for index, item in ipairs(ranked) do
      entries[#entries + 1] = rows.keyed(index, rows.paint("icon", M.type_icon(item.type)) .. " " .. item.query)
    end
    return entries
  end
  local entries = history_rows()

  -- fzf reads the rows through this, again on every reload: the rows built
  -- above first, then the history as it is after a ctrl-d.
  local is_first_load = true
  ---@param fzf_cb fun(entry?: string)
  local function contents(fzf_cb)
    if not is_first_load then
      ranked = M.ranked()
      entries = history_rows()
    end
    is_first_load = false
    for _, entry in ipairs(entries) do
      fzf_cb(entry)
    end
    fzf_cb()
  end

  --- The history entry a picked row stands for.
  ---@param selected string[]|nil
  ---@return {query: string, score: number, type?: string}|nil
  local function selected_item(selected)
    local key = rows.key_of(selected and selected[1])
    return key and ranked[tonumber(key)] or nil
  end

  local fzf = require("fzf-lua")
  fzf.fzf_exec(contents, header.apply(fzf_look.titled("Search history", {
    actions = {
      ["default"] = header.action(function(selected)
        local item = selected_item(selected)
        if not item then return end
        vim.schedule(function()
          local search = require("andrew.vault.search")
          if item.type == "advanced" then
            search.execute_advanced_query(item.query)
          else
            -- Re-execute as live grep with the query pre-filled. `hidden`
            -- as in search.lua's M.search(), which this repeats.
            require("fzf-lua").live_grep(search.builtin_picker_opts("live_grep",
              engine.vault_search_fzf_opts("Vault search", {
                search = item.query,
                hidden = false,
              })
            ))
          end
        end)
      end, "run"),
      -- Deletes the entry, then reloads the list without it; the picker
      -- stays open.
      ["ctrl-d"] = header.action(function(selected)
        local item = selected_item(selected)
        if item then
          M.delete(item.query)
          notify.info("deleted from history: " .. item.query)
        end
      end, "delete", { destructive = true, reload = true }),
    },
    fzf_opts = speed.fzf_opts(speed.since(started), nil, rows.keyed_fzf_opts({
      ["--no-sort"] = "",  -- preserve frecency order
    })),
  })))
end

--- Delete a query from history.
---@param query string
function M.delete(query)
  local db = load_db()
  db[query] = nil
  save_db(db)
end

--- Clear all search history.
function M.clear()
  save_db({})
  notify.info("search history cleared")
end

function M.setup()
  local palette = require("andrew.vault.command_palette")

  vim.api.nvim_create_user_command("VaultSearchHistory", function()
    M.pick()
  end, { desc = "Browse vault search history (frecency-ranked)" })

  vim.api.nvim_create_user_command("VaultSearchHistoryClear", function()
    M.clear()
  end, { desc = "Clear vault search history" })

  -- Palette registrations
  palette.register_command("VaultSearchHistory", "Browse vault search history (frecency-ranked)", "Search", M.pick, "<leader>vfH")
  palette.register_command("VaultSearchHistoryClear", "Clear vault search history", "Search", M.clear)
end

return M
