-- JSONL: one JSON value per line. Highlighting comes from the `json` parser,
-- registered for this filetype in lua/andrew/plugins/treesitter.lua.

-- One record per screen row; `zl` / `zh` scroll sideways. `vim.wo[0][0]` is
-- `:setlocal` (see ftplugin/tex.lua).
vim.wo[0][0].wrap = false

require("andrew.jsonl").attach(vim.api.nvim_get_current_buf())
