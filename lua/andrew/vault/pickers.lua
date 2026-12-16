local config = require("andrew.vault.config")
local engine = require("andrew.vault.engine")
local notify = require("andrew.vault.notify")
local rows = require("andrew.vault.picker_rows")
local speed = require("andrew.vault.picker_speed")
local header = require("andrew.vault.picker_header")

local M = {}

local function notify_sticky_cleared()
  notify.info("sticky project cleared")
end

local function notify_no_projects()
  notify.warn("no projects found in " .. config.dirs.projects .. "/")
end

--- Session-only sticky project: remembers the last-selected project name.
M._sticky_project = nil

--- vim.ui.select `format_item` for project names: project glyph, and the
--- recent glyph after the sticky project. The chosen item stays the bare name.
---@param sticky_project string|nil
---@return fun(item: string): string
local function project_item_formatter(sticky_project)
  return function(item)
    local label = rows.ICONS.project .. " " .. item
    if item == sticky_project then
      label = label .. " " .. rows.ICONS.recent
    end
    return label
  end
end

--- vim.ui.select `format_item` that puts `icon` before each item.
---@param icon string
---@return fun(item: string): string
local function icon_item_formatter(icon)
  return function(item)
    return icon .. " " .. item
  end
end

--- Pick a project from Projects/ that contains a Dashboard.md.
--- Scans the vault's Projects/ directory for subdirectories containing Dashboard.md.
---@param engine_mod table the engine module
---@return string|nil project name, nil if cancelled
function M.project(engine_mod)
  local projects_dir = engine_mod.vault_path .. "/" .. config.dirs.projects
  local entries = {}
  local handle = vim.uv.fs_scandir(projects_dir)
  if handle then
    while true do
      local name = vim.uv.fs_scandir_next(handle)
      if not name then break end
      entries[#entries + 1] = name
    end
  end

  local projects = vim.tbl_filter(function(name)
    return vim.fn.isdirectory(projects_dir .. "/" .. name) == 1
      and vim.fn.filereadable(projects_dir .. "/" .. name .. "/Dashboard.md") == 1
  end, entries)

  table.sort(projects)

  if #projects == 0 then
    notify_no_projects()
    return nil
  end

  -- Promote sticky project to index 1 if it still exists
  local sticky_project = M._sticky_project
  if sticky_project then
    for i, name in ipairs(projects) do
      if name == sticky_project then
        table.remove(projects, i)
        table.insert(projects, 1, sticky_project)
        break
      end
    end
  end

  local choice = engine_mod.select(projects, {
    prompt = "Select project",
    format_item = project_item_formatter(sticky_project),
  })
  if choice == nil then return nil end

  M._sticky_project = choice
  return choice
end

--- Pick a project or "None (General)".
--- Returns the project name, or false if "None" was selected, or nil if cancelled.
---@param engine_mod table the engine module
---@return string|false|nil
function M.project_or_none(engine_mod)
  local projects_dir = engine_mod.vault_path .. "/" .. config.dirs.projects
  local entries = {}
  local handle = vim.uv.fs_scandir(projects_dir)
  if handle then
    while true do
      local name = vim.uv.fs_scandir_next(handle)
      if not name then break end
      entries[#entries + 1] = name
    end
  end

  local projects = vim.tbl_filter(function(name)
    return vim.fn.isdirectory(projects_dir .. "/" .. name) == 1
      and vim.fn.filereadable(projects_dir .. "/" .. name .. "/Dashboard.md") == 1
  end, entries)

  table.sort(projects)

  -- Promote sticky project to index 1 if it still exists
  local sticky_project = M._sticky_project
  if sticky_project then
    for i, name in ipairs(projects) do
      if name == sticky_project then
        table.remove(projects, i)
        table.insert(projects, 1, sticky_project)
        break
      end
    end
  end

  local none_choice = "None (General Meeting)"
  table.insert(projects, 1, none_choice)

  local format_project = project_item_formatter(sticky_project)
  local choice = engine_mod.select(projects, {
    prompt = "Select project",
    ---@param item string
    ---@return string
    format_item = function(item)
      if item == none_choice then
        return rows.ICONS.option .. " " .. item
      end
      return format_project(item)
    end,
  })
  if choice == nil then return nil end
  if choice == none_choice then return false end

  M._sticky_project = choice
  return choice
end

--- Pick an area from Areas/.
---@param engine_mod table the engine module
---@return string|nil area name
function M.area(engine_mod)
  local areas_dir = engine_mod.vault_path .. "/" .. config.dirs.areas
  local areas = {}
  local handle = vim.uv.fs_scandir(areas_dir)
  if handle then
    while true do
      local name, ftype = vim.uv.fs_scandir_next(handle)
      if not name then break end
      if ftype == "directory" then
        areas[#areas + 1] = name
      end
    end
  end

  table.sort(areas)

  if #areas == 0 then
    notify.warn("no areas found in " .. config.dirs.areas .. "/")
    return nil
  end

  return engine_mod.select(areas, { prompt = "Select area", format_item = icon_item_formatter(rows.ICONS.area) })
end

--- Pick a domain from Domains/.
---@param engine_mod table the engine module
---@return string|nil domain name
function M.domain(engine_mod)
  local domains_dir = engine_mod.vault_path .. "/" .. config.dirs.domains
  local domains = {}
  local handle = vim.uv.fs_scandir(domains_dir)
  if handle then
    while true do
      local name, ftype = vim.uv.fs_scandir_next(handle)
      if not name then break end
      if ftype == "directory" then
        domains[#domains + 1] = name
      end
    end
  end

  table.sort(domains)

  if #domains == 0 then
    notify.warn("no domains found in " .. config.dirs.domains .. "/")
    return nil
  end

  return engine_mod.select(domains, { prompt = "Select domain", format_item = icon_item_formatter(rows.ICONS.domain) })
end

--- Clear the sticky project.
function M.clear_sticky()
  M._sticky_project = nil
end

--- Read the current sticky project.
---@return string|nil
function M.get_sticky()
  return M._sticky_project
end

--- Show an fzf picker of projects and open the selected project's Dashboard.md.
function M.pick_project()
  local started = speed.start()
  local projects_dir = engine.vault_path .. "/" .. config.dirs.projects
  local entries = {}
  local handle = vim.uv.fs_scandir(projects_dir)
  if handle then
    while true do
      local name = vim.uv.fs_scandir_next(handle)
      if not name then break end
      entries[#entries + 1] = name
    end
  end

  local projects = vim.tbl_filter(function(name)
    return vim.fn.isdirectory(projects_dir .. "/" .. name) == 1
      and vim.fn.filereadable(projects_dir .. "/" .. name .. "/Dashboard.md") == 1
  end, entries)

  table.sort(projects)

  if #projects == 0 then
    notify_no_projects()
    return
  end

  local name_width = 0
  for _, name in ipairs(projects) do
    name_width = math.max(name_width, rows.width(name))
  end

  -- Vault-relative Dashboard paths: fzf-lua's file actions and the builtin
  -- previewer resolve them against the picker's cwd (the vault).
  local project_rows = {} ---@type string[]
  for _, name in ipairs(projects) do
    project_rows[#project_rows + 1] = rows.file_row({
      icon = rows.ICONS.project,
      badges = { rows.pad(rows.paint("text", name), name_width) },
      path = config.dirs.projects .. "/" .. name .. "/Dashboard.md",
    })
  end

  require("fzf-lua").fzf_exec(project_rows, header.apply(engine.vault_fzf_opts("Projects", {
    previewer = "builtin",
    actions = engine.vault_fzf_actions(),
    fzf_opts = speed.fzf_opts(speed.since(started)),
  })))
end

function M.setup()
  local palette = require("andrew.vault.command_palette")

  vim.api.nvim_create_user_command("VaultProjects", function()
    M.pick_project()
  end, { desc = "Pick a vault project and open its dashboard" })

  vim.keymap.set("n", "<leader>vfp", function()
    M.pick_project()
  end, { desc = "Find: project dashboard", silent = true })

  -- Auto-detect sticky project from buffer path on BufEnter
  local projects_prefix = engine.vault_path .. "/" .. config.dirs.projects .. "/"
  vim.api.nvim_create_autocmd("BufEnter", {
    group = vim.api.nvim_create_augroup("VaultStickyProject", { clear = true }),
    pattern = "*.md",
    callback = function(ev)
      local bufpath = ev.match
      if bufpath:sub(1, #projects_prefix) == projects_prefix then
        local rest = bufpath:sub(#projects_prefix + 1)
        local project_name = rest:match("^([^/]+)")
        if project_name and vim.fn.isdirectory(projects_prefix .. project_name) == 1 then
          M._sticky_project = project_name
        end
      end
    end,
  })

  -- VaultStickyProject: show current or pick one
  vim.api.nvim_create_user_command("VaultStickyProject", function()
    if M._sticky_project then
      notify.info("sticky project: " .. M._sticky_project)
    else
      notify.info("no sticky project set")
    end
    vim.ui.select({ "Keep", "Pick new", "Clear" }, { prompt = "Sticky project" }, function(choice)
      if choice == "Pick new" then
        engine.run(function()
          local name = M.project(engine)
          if name then
            M._sticky_project = name
            notify.info("sticky project set: " .. name)
          end
        end)
      elseif choice == "Clear" then
        M.clear_sticky()
        notify_sticky_cleared()
      end
    end)
  end, { desc = "Show/set sticky project" })

  -- VaultStickyClear: clear the sticky project
  vim.api.nvim_create_user_command("VaultStickyClear", function()
    M.clear_sticky()
    notify_sticky_cleared()
  end, { desc = "Clear sticky project" })

  -- <leader>vP: show/set sticky project
  vim.keymap.set("n", "<leader>vP", function()
    vim.cmd("VaultStickyProject")
  end, { desc = "Sticky project: show/set", silent = true })

  -- Palette registrations
  palette.register_command("VaultProjects", "Pick a vault project and open its dashboard", "Meta", function()
    M.pick_project()
  end, "<leader>vfp")
  palette.register_command("VaultStickyProject", "Show/set sticky project", "Meta", function()
    vim.cmd("VaultStickyProject")
  end, "<leader>vP")
  palette.register_command("VaultStickyClear", "Clear sticky project", "Meta", function()
    M.clear_sticky()
    notify_sticky_cleared()
  end)
end

return M
