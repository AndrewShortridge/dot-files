-- scripts/fortran-extras-stdio.lua -- fortran-extras as a stdio language server.
--
-- The in-process Fortran server (lua/andrew/fortran/lsp.lua) for an editor
-- that is not Neovim: a headless Neovim runs this script and speaks LSP on
-- its stdin and stdout. The work is in lua/andrew/fortran/lsp_stdio.lua.
--
-- The editor's server command:
--
--   nvim --headless -u NONE -i NONE -l ~/.config/nvim/scripts/fortran-extras-stdio.lua
--
-- with `{ "fortls": true }` as its initializationOptions when fortls serves
-- the same files. In Helix's languages.toml:
--
--   [language-server.fortran-extras]
--   command = "nvim"
--   args = ["--headless", "-u", "NONE", "-i", "NONE", "-l", "<this file>"]
--   config = { fortls = true }
--
-- The initializationOptions reach the server untouched. Add
-- `"semanticTokens": true` (Zed does) for the MPI/OpenMP colouring as
-- semantic tokens; without it the server advertises none.

local source = debug.getinfo(1, "S").source
local config_root =
  vim.fn.fnamemodify(source:sub(1, 1) == "@" and source:sub(2) or source, ":p:h:h")

-- This checkout's modules, not those of whatever `stdpath("config")` names.
package.path = config_root .. "/lua/?.lua;" .. package.path

-- The project scanner runs ripgrep, which on this machine is conda's. init.lua
-- puts conda on PATH for the same reason, and `-u NONE` skips init.lua.
vim.env.PATH = vim.fn.expand("$HOME/miniconda3/bin") .. ":" .. vim.env.PATH

require("andrew.fortran.lsp_stdio").serve()
