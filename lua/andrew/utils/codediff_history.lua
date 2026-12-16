-- =============================================================================
-- CodeDiff repository history: <CR> on a commit opens the review tab
-- =============================================================================
-- `<leader>gT` (`:CodeDiff history`) lists the repository's commits. Upstream,
-- <CR> on a commit only unfolds its files inside the list. Here it opens the
-- commit in the review tab instead -- changed-files explorer on the left,
-- two-pane diff on the right, what `<leader>gV` opens -- and `q` there brings
-- you back to the list. That is tuicr's order: pick a commit, then review it.
--
-- <CR> on anything that is not a commit (a file row of a commit unfolded with
-- the mouse, a directory) keeps upstream's behaviour, by calling upstream's
-- own mapping. File history (`<leader>gt`) is left alone: <CR> there already
-- shows the file at that commit.
--
-- CodeDiff has no public way to read the row under the cursor, so `attach`
-- reads the history panel through `codediff.ui.lifecycle` (internal). If an
-- update moves it, `attach` does nothing and <CR> is upstream's again.
--
-- Pinned by tests/codediff_history_spec.lua.

local M = {}

--- Review tab -> the history tab it was opened from, for `q` to return to.
---@type table<integer, integer>
local history_tab_of = {}

--- The history tab a review is being opened from, until its CodeDiffOpen.
---@type integer?
local opening_from

--- Open the review tab on what `commit` changed.
---@param history_tab integer
---@param commit string full hash
---@param git_root string
local function review_commit(history_tab, commit, git_root)
  local arguments, error_message = require("andrew.utils.codediff_pickers").commit_review_arguments(commit, git_root)
  if not arguments then
    vim.notify("CodeDiff history: " .. error_message, vim.log.levels.WARN)
    return
  end
  opening_from = history_tab
  vim.cmd({ cmd = "CodeDiff", args = arguments })
end

--- Rebind <CR> in the repository-history panel of `tabpage`.
---@param tabpage integer
function M.attach(tabpage)
  local ok, lifecycle = pcall(require, "codediff.ui.lifecycle")
  local history = ok and lifecycle.get_panel_view(tabpage)
  if not (history and history.tree and history.bufnr and history.data) or history.is_single_file_mode then
    return
  end
  local upstream = vim.api.nvim_buf_call(history.bufnr, function()
    return vim.fn.maparg("<CR>", "n", false, true)
  end)
  vim.keymap.set("n", "<CR>", function()
    local node = history.tree:get_node()
    local data = node and node.data
    if data and data.type == "commit" then
      review_commit(tabpage, data.hash, history.data.git_root)
    elseif upstream.callback then
      upstream.callback()
    end
  end, { buffer = history.bufnr, nowait = true, silent = true, desc = "Review the commit / open the file" })
end

function M.setup()
  local group = vim.api.nvim_create_augroup("andrew_codediff_history", { clear = true })
  vim.api.nvim_create_autocmd("User", {
    group = group,
    pattern = "CodeDiffOpen",
    callback = function(event)
      local data = event.data or {}
      if data.mode == "history" then
        M.attach(data.tabpage)
      elseif opening_from then
        history_tab_of[data.tabpage] = opening_from
        opening_from = nil
      end
    end,
  })
  vim.api.nvim_create_autocmd("User", {
    group = group,
    pattern = "CodeDiffClose",
    callback = function(event)
      local review_tab = (event.data or {}).tabpage
      local history_tab = history_tab_of[review_tab]
      history_tab_of[review_tab] = nil
      if history_tab then
        -- After CodeDiff's own `tabclose`, which lands on the tab to the right.
        vim.schedule(function()
          if vim.api.nvim_tabpage_is_valid(history_tab) then
            vim.api.nvim_set_current_tabpage(history_tab)
          end
        end)
      end
    end,
  })
end

return M
