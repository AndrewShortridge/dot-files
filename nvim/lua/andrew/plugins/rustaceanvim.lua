-- =============================================================================
-- Rust Development Plugin (rustaceanvim)
-- =============================================================================
-- Comprehensive Rust development plugin that provides enhanced LSP support,
-- debugging integration, and Rust-specific commands.
-- Repository: https://github.com/mrcjkb/rustaceanvim

return {
  -- Plugin: rustaceanvim - Supercharge your Rust experience
  -- Repository: https://github.com/mrcjkb/rustaceanvim
  "mrcjkb/rustaceanvim",

  -- Version constraint: Use latest v9.x
  -- (bumped from ^6: v6.9.7 calls the deprecated vim.lsp.get_buffers_by_client_id
  --  on rust-analyzer init; fixed in v7.0.0+. v9 requires nvim >= 0.12, which we have.
  --  No config-schema breaking changes across v7/v8/v9 affect this setup.)
  version = "^9",

  -- Lazy-load on rust filetype. The plugin is purely filetype-driven (it acts on
  -- rust buffers via vim.g.rustaceanvim), so there is no reason to load it — or its
  -- nvim-dap dependency — at startup for non-rust filetypes. `ft` implies lazy.
  ft = { "rust" },

  -- Dependencies
  dependencies = {
    "mfussenegger/nvim-dap",
  },

  -- =============================================================================
  -- Plugin Configuration
  -- =============================================================================
  -- Set vim.g.rustaceanvim at startup via `init` (runs WITHOUT loading the plugin),
  -- because rustaceanvim reads this global as it loads on the first rust buffer.
  -- (Using `config` would set it only after load has already begun — too late.)
  init = function()
    -- =============================================================================
    -- CodeLLDB Debug Adapter Setup (via Mason)
    -- =============================================================================
    -- NOTE: the adapter table is built inline rather than via
    -- require("rustaceanvim.config").get_codelldb_adapter — `init` runs at startup
    -- before the lazy-gated plugin is on the runtimepath, so requiring it would
    -- fail. This table is byte-identical to that helper's return value.

    -- Mason installs packages to ~/.local/share/nvim/mason/packages/
    local mason_path = vim.fn.stdpath("data") .. "/mason/packages/codelldb"
    local extension_path = mason_path .. "/extension/"
    local codelldb_path = extension_path .. "adapter/codelldb"
    -- Use .so for Linux, .dylib for macOS
    local liblldb_path = extension_path .. "lldb/lib/liblldb.so"

    -- Default DAP config (no adapter if codelldb not installed)
    local dap_adapter = nil

    -- Configure codelldb adapter if installed
    if vim.fn.executable(codelldb_path) == 1 then
      -- Mirrors rustaceanvim.config.get_codelldb_adapter(codelldb_path, liblldb_path)
      dap_adapter = {
        type = "server",
        port = "${port}",
        host = "127.0.0.1",
        executable = {
          command = codelldb_path,
          args = { "--liblldb", liblldb_path, "--port", "${port}" },
        },
      }
    end

    vim.g.rustaceanvim = {
      -- =============================================================================
      -- LSP Server Settings
      -- =============================================================================
      server = {
        -- Capabilities are inherited from default LSP config
        on_attach = function(_, bufnr)
          -- =============================================================================
          -- Rust-specific Keybindings
          -- =============================================================================
          local opts = { buffer = bufnr, silent = true }

          -- Code actions (grouped by category)
          opts.desc = "Rust code actions"
          vim.keymap.set("n", "<leader>ca", function()
            vim.cmd.RustLsp("codeAction")
          end, opts)

          -- Enhanced hover with actions
          opts.desc = "Rust hover actions"
          vim.keymap.set("n", "K", function()
            vim.cmd.RustLsp({ "hover", "actions" })
          end, opts)

          -- Runnables (run main, examples, etc.)
          opts.desc = "Rust runnables"
          vim.keymap.set("n", "<leader>rr", function()
            vim.cmd.RustLsp("runnables")
          end, opts)

          -- Debuggables (debug with DAP)
          opts.desc = "Rust debuggables"
          vim.keymap.set("n", "<leader>rd", function()
            vim.cmd.RustLsp("debuggables")
          end, opts)

          -- Testables (run tests)
          opts.desc = "Rust testables"
          vim.keymap.set("n", "<leader>rt", function()
            vim.cmd.RustLsp("testables")
          end, opts)

          -- Expand macro recursively
          opts.desc = "Expand macro"
          vim.keymap.set("n", "<leader>rm", function()
            vim.cmd.RustLsp("expandMacro")
          end, opts)

          -- Open Cargo.toml
          opts.desc = "Open Cargo.toml"
          vim.keymap.set("n", "<leader>rc", function()
            vim.cmd.RustLsp("openCargo")
          end, opts)

          -- Parent module
          opts.desc = "Go to parent module"
          vim.keymap.set("n", "<leader>rp", function()
            vim.cmd.RustLsp("parentModule")
          end, opts)

          -- Join lines (Rust-aware)
          opts.desc = "Join lines"
          vim.keymap.set("n", "J", function()
            vim.cmd.RustLsp("joinLines")
          end, opts)

          -- Explain error
          opts.desc = "Explain error"
          vim.keymap.set("n", "<leader>re", function()
            vim.cmd.RustLsp("explainError")
          end, opts)

          -- Render diagnostics
          opts.desc = "Render diagnostics"
          vim.keymap.set("n", "<leader>rD", function()
            vim.cmd.RustLsp("renderDiagnostic")
          end, opts)
        end,

        -- rust-analyzer: the rustup proxy Helix pins (it picks each
        -- directory's toolchain from rust-toolchain.toml), not mason's copy
        -- that comes first on $PATH, behind Helix's
        -- servers/lsp-diagnostic-filter.py (servers/filtered/rust-analyzer is a
        -- symlink to it): its live diagnostics stay until rustc/clippy report
        -- the same finding on save, then the filter drops rust-analyzer's copy.
        -- The pairs and measurements are in Helix's languages.toml.
        cmd = {
          vim.fn.expand("$HOME/.config/helix/servers/filtered/rust-analyzer"),
          "--drop-duplicate-on-line",
          "*@rust-analyzer=*@rustc",
          "--drop-duplicate-on-line",
          "*@rust-analyzer=*@clippy",
          "--drop-duplicate-on-line",
          "E0107@rust-analyzer=E0061@rustc",
          "--drop-duplicate-on-line",
          "E0107@rust-analyzer=E0057@rustc",
          "--drop-duplicate-on-line",
          "E0107@rust-analyzer=E0060@rustc",
          "--drop-duplicate-on-line",
          "undeclared-label@rust-analyzer=E0426@rustc",
          "--drop-duplicate-on-line",
          "unresolved-extern-crate@rust-analyzer=E0463@rustc",
          "--drop-duplicate-on-line",
          "trait-impl-incorrect-safety@rust-analyzer=E0199@rustc",
          "--drop-duplicate-on-line",
          "trait-impl-incorrect-safety@rust-analyzer=E0200@rustc",
          "--drop-duplicate-on-line",
          "syntax-error@rust-analyzer=@rustc",
          "--drop-duplicate-on-line",
          "typed-hole@rust-analyzer=@rustc",
          "--drop-duplicate-on-line",
          "macro-error@rust-analyzer=@rustc",
          "--",
          vim.fn.expand("$HOME/.cargo/bin/rust-analyzer"),
        },

        -- Helix's [language-server.rust-analyzer] config, key for key
        -- (tests/lsp_server_config_spec.lua fails when they drift), plus the
        -- display-only inlay hints below.
        default_settings = {
          ["rust-analyzer"] = {
            -- clippy on save, clippy::pedantic for every workspace member
            -- whose [lints] set no clippy level: Helix's script. Not
            -- `extraArgs = { "--", "-W", "clippy::pedantic" }`, which overrode
            -- a project's own [lints] allows (measured in Helix's notes).
            check = {
              overrideCommand = {
                vim.fn.expand("$HOME/.config/helix/servers/cargo-clippy-check.sh"),
              },
            },

            -- Default features and no examples/tests/benches indexed, as in
            -- Helix: `allFeatures = true` (this config's old setting) pulled in
            -- jemalloc/wasmtime/clipboard and slowed indexing on large crates,
            -- and the script checks with default features, so diagnostics
            -- would come from a different build than the one analysed.
            cargo = {
              allTargets = false,
              features = {},
              buildScripts = { enable = true },
            },

            cachePriming = { enable = true, numThreads = "physical" },
            workspace = { symbol = { search = { scope = "workspace", kind = "all_symbols" } } },

            -- Inlay hints configuration
            inlayHints = {
              -- Show type hints for bindings
              bindingModeHints = { enable = true },
              -- Show closure return type hints
              closureReturnTypeHints = { enable = "always" },
              -- Show lifetime elision hints
              lifetimeElisionHints = { enable = "always" },
            },
          },
        },
      },

      -- =============================================================================
      -- DAP (Debugging) Configuration
      -- =============================================================================
      dap = {
        -- Use CodeLLDB adapter from Mason (if installed)
        adapter = dap_adapter,
      },
    }
  end,
}
