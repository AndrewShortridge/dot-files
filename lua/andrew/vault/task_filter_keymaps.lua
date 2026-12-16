--- task_filter_keymaps.lua -- the `f` key group that sets a task filter.
---
--- The kanban board and the task timeline bind the same keys in their float:
--- `f` followed by a clause key (task_filter.CLAUSES) prompts for that clause,
--- and `fr` clears every clause. The keys come as float keys (ui.float_keys),
--- so the float's key hint lists them under "filter"; which-key shows the
--- group as "Filter".

local task_filter = require("andrew.vault.task_filter")
local notify = require("andrew.vault.notify")

local M = {}

---@class TaskFilterView
---@field name string                  how keymap descriptions name the view ("kanban", "timeline")
---@field get fun(): TaskFilter        the view's current filter
---@field set fun(filter: TaskFilter)  give the view a new filter and redraw it

--- The filter keys of a view, for ui.float_keys / ui.bind_float_keys.
---@param view TaskFilterView
---@return VaultFloatKey[]
function M.keys(view)
  local keys = {} ---@type VaultFloatKey[]
  for _, clause in ipairs(task_filter.CLAUSES) do
    keys[#keys + 1] = {
      hint = clause.name,
      group = "filter",
      bindings = { {
        key = "f" .. clause.key,
        desc = "Vault: " .. view.name .. " filter by " .. clause.description,
        run = function()
          vim.ui.input({ prompt = clause.prompt(), default = view.get().values[clause.name] }, function(input)
            if input == nil then return end
            local filter, error_message = task_filter.set_clause(view.get(), clause.name, input)
            if not filter then
              notify.warn("task filter not changed: " .. (error_message or "invalid value"))
              return
            end
            view.set(filter)
          end)
        end,
      } },
    }
  end
  keys[#keys + 1] = {
    hint = "clear",
    group = "filter",
    bindings = { {
      key = "fr",
      desc = "Vault: " .. view.name .. " reset filters",
      run = function() view.set(task_filter.new()) end,
    } },
  }
  return keys
end

--- Name the `f` group for which-key in a view's buffer.
---@param bufnr integer
function M.name_group(bufnr)
  local has_which_key, which_key = pcall(require, "which-key")
  if has_which_key then
    which_key.add({ { "f", group = "Filter", buffer = bufnr } })
  end
end

return M
