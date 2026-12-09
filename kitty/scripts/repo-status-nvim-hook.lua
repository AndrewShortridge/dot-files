-- repo-status-nvim-hook.lua: tells kitty's Workspace watcher that a file nvim
-- wrote, or a git command fugitive ran, may have changed a repository, so the
-- Sidebar row with it as its Workspace repo updates its Repo status without a
-- shell command.
--
-- Loaded from the nvim config's init.lua. Each event sets the kitty user var
-- `repo_touched` to a directory and clears it in the same write: kitty calls
-- the watcher on every set, so a repeated directory is still an event, and the
-- cleared var never shows in `kitty @ ls` or a saved session. The watcher
-- (kitty_workspaces_watcher.on_set_user_var; the name is
-- kitty_workspaces.workspace_repos.REPO_TOUCHED_VAR there) touches the
-- repository the directory is in when a Sidebar row shows it.
--
-- The directory is the written file's (`BufWritePost`), or the git directory
-- fugitive names in `g:fugitive_event` on `User FugitiveChanged`, which it
-- sends once its git command exits. That one clears the dirty mark after
-- `:Git commit`: fugitive commits only after the message buffer is written and
-- closed, so the check the write starts usually runs before the commit exists.
--
-- Silent outside kitty ($KITTY_WINDOW_ID unset) and with no terminal UI:
-- nvim_ui_send (nvim 0.12+) writes only to UIs on a tty, so headless, `-es`
-- and `--embed` nvim write nothing, and an older nvim registers nothing.

local window = vim.env.KITTY_WINDOW_ID
if window == nil or window == "" or vim.api.nvim_ui_send == nil then
  return
end

local VAR = "repo_touched"

---@param directory string
local function touched(directory)
  vim.api.nvim_ui_send(
    ("\27]1337;SetUserVar=%s=%s\a\27]1337;SetUserVar=%s\a"):format(VAR, vim.base64.encode(directory), VAR)
  )
end

local group = vim.api.nvim_create_augroup("repo_status_touched", { clear = true })
vim.api.nvim_create_autocmd("BufWritePost", {
  group = group,
  desc = "Tell kitty's Workspace watcher the written file's directory",
  callback = function(event)
    touched(vim.fs.dirname(event.match))
  end,
})
vim.api.nvim_create_autocmd("User", {
  group = group,
  pattern = "FugitiveChanged",
  desc = "Tell kitty's Workspace watcher the git directory fugitive ran a command in",
  callback = function()
    local git_dir = vim.g.fugitive_event
    if type(git_dir) == "string" and git_dir ~= "" then
      touched(git_dir)
    end
  end,
})
