-- User-level luacheck configuration: luacheck reads it when no .luacheckrc is
-- found in the directory it runs in or any parent (a project's own file wins
-- and this one is then not read at all). Helix and Neovim run luacheck through
-- ~/.config/helix/servers/cli-lint-server.py, from the linted file's directory.
--
-- Run: luacheck FILE   (/home/andrew/.local/bin/luacheck, 1.2.0, the release binary)
--
-- One job per tool for Lua (~/.config/helix/languages.toml "Strict checking"):
--   lua-language-server -> types, globals, unused locals, shadowing, syntax
--   luacheck            -> ONLY the checks lua-language-server has no
--                          counterpart for: dead stores, loops that run at
--                          most once, cyclomatic complexity, error-prone
--                          negations, writes to read-only globals
--   stylua              -> layout (line length, whitespace, indentation)
--
-- Measured on ~/.config/nvim/lua (335 files, 133k lines):
--   luacheck defaults (std luajit, vim global)   1139 warnings
--   this file                                     374 warnings: 365 functions
--     over complexity 10, 6 dead stores (W311), 3 loops that never loop (W512)

std = "luajit" -- Neovim's Lua; lua-language-server is set to the same runtime

-- Writable, so `vim.g.x = 1` / `vim.opt.x = ...` are not "setting a field of a
-- read-only global" (W122, 252 false positives on the nvim config).
globals = { "vim" }

-- McCabe's threshold, as fortitude S901 in the Fortran setup.
max_cyclomatic_complexity = 10

ignore = {
  -- lua-language-server reports these (measured on a probe file, same line):
  "11", -- global set / mutated / read: lowercase-global, undefined-global
  "14", -- undefined field of a global: undefined-field, inject-field
  "21", -- unused variable / argument / loop variable: unused-local
  "23", -- variable never accessed: unused-local
  -- `local t = {}; t.x = 1`: unused-local. luacheck's other hits are
  -- `---@class` tables that only carry methods (7 in the plugin files).
  "241", -- variable is mutated but never accessed
  "314", -- table field overwritten before use: duplicate-index
  "4", -- shadowing and redefinition: redefined-local
  "521", -- unused label: unused-label
  -- unreachable-code; luacheck's other hits are `if false then` blocks kept
  -- for type annotations (3 of 4 in the plugin files).
  "511", -- unreachable code
  "54", -- empty block: empty-block
  "571", -- `for i = #t, 1`: count-down-loop
  -- stylua's job (and lua-language-server's trailing-space):
  "6", -- whitespace, indentation, line length
}
-- Not ignorable in luacheck: E011 syntax errors. lua-language-server reports
-- them, so the bridge drops them (`--skip-code E011` in languages.toml).
