-- =============================================================================
-- Code Formatter Configuration (conform.nvim)
-- =============================================================================
-- Configures conform.nvim for automatic and manual code formatting.
-- Formatters are applied on save for supported file types.

return {
  -- Plugin: conform.nvim - Flexible formatter plugin for Neovim
  -- Repository: https://github.com/stevearc/conform.nvim
  "stevearc/conform.nvim",

  -- Load just before the first save so the format autocmd is registered
  -- without paying the startup cost (matches the BufWritePre the config wires up)
  event = { "BufWritePre" },

  -- Expose ConformInfo command for debugging
  cmd = { "ConformInfo" },

  -- =============================================================================
  -- Manual formatting keys (LazyVim <leader>cf / <leader>cF)
  -- =============================================================================
  -- There was no format keymap at all before this -- vim.lsp.buf.format is never
  -- called anywhere in the config and conform only ran on write, so a buffer
  -- could not be formatted on demand or formatted at all once <leader>uf turned
  -- format-on-save off.
  --
  -- <leader>cf deliberately does NOT consult the autoformat gate: it is the
  -- "force" path, matching LazyVim.format({ force = true }).
  keys = {
    {
      "<leader>cf",
      function()
        require("conform").format({ async = false, lsp_fallback = true, timeout_ms = 3000 })
      end,
      mode = { "n", "x" },
      desc = "Format",
    },
    {
      "<leader>cF",
      function()
        -- Formats fenced code blocks inside markdown/docs using each block's
        -- own language formatter.
        require("conform").format({ formatters = { "injected" }, timeout_ms = 3000 })
      end,
      mode = { "n", "x" },
      desc = "Format Injected Langs",
    },
  },

  -- =============================================================================
  -- Plugin Configuration
  -- =============================================================================
  config = function()
    -- Load conform module
    local conform = require("conform")

    -- Each formatter is the command Helix pins in ~/.config/helix/languages.toml
    -- (conda's stylua; mason's ruff and clang-format; the wrappers in
    -- ~/.config/helix/servers for prettier, fprettify, rustfmt and shfmt),
    -- falling back to the bare name where that path does not exist (the
    -- Apptainer image). The bare name alone is not the same tool: $PATH puts
    -- mason first, and mason has a prettier of its own. $FILENAME is the
    -- buffer's absolute path, Helix's %{file_path_absolute}.
    ---@param path string
    ---@return string
    local function pinned(path)
      path = vim.fn.expand(path)
      return vim.fn.executable(path) == 1 and path or vim.fs.basename(path)
    end

    -- Configure conform with formatters and options
    conform.setup({
      -- =============================================================================
      -- Auto-format on Save
      -- =============================================================================
      -- Gated on the autoformat toggle (<leader>uf global / <leader>uF buffer).
      -- Returning nil skips formatting for this write; returning the opts table
      -- is what the old static table did unconditionally.
      --
      -- Fortran is NOT formatted on save, as in Helix (its fortran [[language]]
      -- sets no `auto-format`; tests/lsp_server_config_spec.lua checks the two
      -- agree). fprettify still runs on <leader>cf, Helix's :format.
      format_on_save = function(bufnr)
        if
          vim.bo[bufnr].filetype == "fortran"
          or not require("andrew.utils.autoformat").enabled(bufnr)
        then
          return
        end
        return {
          -- Timeout for formatting (1 second)
          timeout_ms = 1000,

          -- Fallback to LSP formatting if no formatter available
          lsp_fallback = true,
        }
      end,

      -- =============================================================================
      -- Formatter Definitions
      -- =============================================================================
      -- Each formatter specifies the command and arguments for formatting

      formatters = {
        -- stylua: Lua formatter (from conda); .styluaignore applies
        stylua = {
          command = pinned("$HOME/miniconda3/bin/stylua"),
          args = {
            "--search-parent-directories",
            "--respect-ignores",
            "--stdin-filepath",
            "$FILENAME",
            "-",
          },
          stdin = true,
        },

        -- ruff format: Python formatter (mason's, as Helix's); the project's
        -- exclude applies to the buffer too (--force-exclude)
        ruff_format = {
          command = pinned(vim.fn.stdpath("data") .. "/mason/bin/ruff"),
          args = { "format", "--force-exclude", "--stdin-filename", "$FILENAME", "-" },
          stdin = true,
        },

        -- prettier: JavaScript/TypeScript/JSON/YAML/etc formatter, run from
        -- the project root so .prettierignore applies (the wrapper)
        prettier = {
          command = pinned("$HOME/.config/helix/servers/prettier-stdin.sh"),
          args = { "$FILENAME" },
          stdin = true,
        },

        -- fprettify: Fortran formatter, Helix's wrapper and arguments exactly
        -- (tests/lsp_server_config_spec.lua): the .fprettify.rc files for the
        -- file's path (indent 2 from ~/.fprettify.rc), `--case 1 1 1 1` for
        -- lowercase keywords, intrinsics, operators and constants; code whose
        -- scopes do not close is refused, not re-indented.
        -- Free form only: Helix's fortran-fixed language (.f .for .ftn .f77)
        -- has no formatter, and fprettify does not handle fixed form.
        fprettify = {
          command = pinned("$HOME/.config/helix/servers/fprettify-stdin.py"),
          args = { "$FILENAME", "--case", "1", "1", "1", "1" },
          stdin = true,
          condition = function(_, ctx)
            return not require("andrew.fortran.scan").is_fixed(ctx.buf)
          end,
        },

        -- rustfmt with the crate's edition and rustfmt.toml (the wrapper),
        -- instead of rust-analyzer's LSP formatting
        rustfmt = {
          command = pinned("$HOME/.config/helix/servers/rustfmt-stdin.py"),
          args = { "$FILENAME" },
          stdin = true,
        },

        -- clang-format (mason's): the project's .clang-format, else LLVM style
        ["clang-format"] = {
          command = pinned(vim.fn.stdpath("data") .. "/mason/bin/clang-format"),
          args = { "--assume-filename", "$FILENAME" },
          stdin = true,
        },

        -- shfmt -i 2 -ci -bn, or a project's .editorconfig (the wrapper)
        shfmt = {
          command = pinned("$HOME/.config/helix/servers/shfmt-stdin.sh"),
          args = { "$FILENAME" },
          stdin = true,
        },

        -- Used by <leader>cF. ignore_errors keeps one unformattable fenced
        -- block from aborting the whole document (LazyVim sets the same).
        injected = { options = { ignore_errors = true } },
      },

      -- =============================================================================
      -- Formatter Mapping by File Type
      -- =============================================================================
      -- Maps file types to their appropriate formatters

      formatters_by_ft = {
        -- Lua files use stylua
        lua = { "stylua" },

        -- Rust, C/C++ and shell, as in Helix
        rust = { "rustfmt" },
        c = { "clang-format" },
        cpp = { "clang-format" },
        sh = { "shfmt" },

        -- Python files use ruff format
        python = { "ruff_format" },

        -- JavaScript/TypeScript files use prettier
        javascript = { "prettier" },
        javascriptreact = { "prettier" },
        typescript = { "prettier" },
        typescriptreact = { "prettier" },

        -- Vue, CSS, HTML use prettier
        vue = { "prettier" },
        css = { "prettier" },
        scss = { "prettier" },
        html = { "prettier" },

        -- Configuration files use prettier
        json = { "prettier" },
        yaml = { "prettier" },
        markdown = { "prettier" },

        -- Fortran files use fprettify
        fortran = { "fprettify" },
      },
    })

    -- =============================================================================
    -- Format on Save
    -- =============================================================================
    -- Handled entirely by conform's own BufWritePre autocmd, installed from the
    -- `format_on_save` option above with pattern "*".
    --
    -- There used to be a SECOND BufWritePre autocmd here (augroup ConformFormat)
    -- with a hand-maintained pattern list. It was pure cost: the list was a
    -- strict subset of conform's "*" so it added no coverage (it even missed
    -- *.vue, which formatters_by_ft handles), and because conform registers its
    -- autocmd first and runs synchronously, conform's pass was always the one
    -- that reached disk. The second pass spawned another formatter process whose
    -- output landed in the buffer AFTER the write -- invisible while formatters
    -- are idempotent, and a buffer left dirty with content differing from disk
    -- when they are not. Removed; every filetype it listed is still formatted.
  end,
}
