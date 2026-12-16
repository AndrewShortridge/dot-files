-- =============================================================================
-- Language Server Protocol Configuration
-- =============================================================================
-- Configures LSP servers, diagnostics, and LSP-related keybindings.
-- This module provides code intelligence features: completion, go-to-definition,
-- hover documentation, diagnostics, and code actions.

return {
  -- Plugin: nvim-lspconfig - LSP configuration utilities for Neovim
  -- Repository: https://github.com/neovim/nvim-lspconfig
  "neovim/nvim-lspconfig",

  -- Load only for filetypes that have a configured/native LSP server. No client
  -- attaches to markdown/text, so those buffers must not pull lspconfig in.
  -- (ft, NOT event — lazy.nvim ORs the two, so keeping event yields zero savings.)
  ft = require("andrew.lsp_filetypes"),

  -- =============================================================================
  -- Plugin Dependencies
  -- =============================================================================
  dependencies = {
    -- File operations: Rename/move files with LSP awareness
    { "antosha417/nvim-lsp-file-operations", config = true },

    -- Neovim Lua development: Faster LuaLS setup with lazy workspace libraries
    {
      "folke/lazydev.nvim",
      ft = "lua",
      opts = {
        library = {
          -- Load luvit types when vim.uv is referenced
          { path = "${3rd}/luv/library", words = { "vim%.uv" } },
          -- Load a plugin's types when a file names its global or its
          -- classes, not only when it require()s the plugin: specs annotate
          -- fakes as `Snacks` / `LazyPluginSpec` without requiring them, and
          -- those names were undefined unless another open buffer happened
          -- to require the plugin.
          { path = "snacks.nvim", words = { "Snacks" } },
          { path = "lazy.nvim", words = { "Lazy%u" } },
        },
      },
    },
  },

  -- =============================================================================
  -- Plugin Configuration
  -- =============================================================================
  config = function()
    -- =============================================================================
    -- LSP Float Presentation
    -- =============================================================================
    -- Border, title, line numbers, wrap and the size CAP all live in
    -- andrew.lsp_float. They used to be ~75 lines of local functions right here,
    -- inside this `config` closure, which meant no spec could reach them and two
    -- visible defects (floats SET to a fixed size instead of capped; every float
    -- titled "PY-LSP ...") survived unnoticed. The module is at the
    -- andrew.lsp_float level, NOT under plugins/, because lazy.lua imports every
    -- file under andrew/plugins/lsp as a plugin spec.
    require("andrew.lsp_float").setup()

    -- =============================================================================
    -- LSP Capabilities Configuration
    -- =============================================================================
    -- Neovim's defaults plus the completion capabilities blink.cmp implements.
    -- Those come from a static copy, NOT from require("blink.cmp"): that call
    -- loaded blink.cmp and LuaSnip while the file was opening, just to read a
    -- constant table. See andrew.lsp_capabilities.
    local capabilities = vim.tbl_deep_extend(
      "force",
      vim.lsp.protocol.make_client_capabilities(),
      require("andrew.lsp_capabilities").COMPLETION
    )

    -- nvim-lsp-file-operations advertises workspace.fileOperations, which is
    -- what <leader>cR (Rename File) is gated on. It installs itself by patching
    -- `lspconfig.util.default_config` -- a path this config never takes, since
    -- servers are configured with vim.lsp.config("*") below. Loading the plugin
    -- is therefore NOT enough: without this merge every fileOperations flag
    -- stays false and the keymap can never bind, in any buffer, in any
    -- language. Verified by an empirical keymap diff, 2026-09-06.
    local ok_fo, file_ops = pcall(require, "lsp-file-operations")
    if ok_fo and type(file_ops.default_capabilities) == "function" then
      capabilities = vim.tbl_deep_extend("force", capabilities, file_ops.default_capabilities())
    end

    -- Set default capabilities for all LSP servers
    vim.lsp.config("*", {
      capabilities = capabilities,
    })

    -- =============================================================================
    -- LSP Keybindings
    -- =============================================================================
    -- Define buffer-local keybindings when LSP attaches to a buffer

    local keymap = vim.keymap

    -- Create autocmd group for LSP configuration
    -- =============================================================================
    -- Neovim's built-in LSP keymaps (nvim 0.12 defaults)
    -- =============================================================================
    -- 0.12 sets grn/gra/grx/grr/gri/grt and gO unconditionally at startup, NOT
    -- on LspAttach (runtime lua/vim/_core/defaults.lua:203-235). We bind `gr`
    -- itself to References, so leaving the gr* defaults in place would make
    -- every `gr` press wait out timeoutlen (500ms here) to see whether an n/a/
    -- x/r/i/t follows. Every one of them has a replacement in the gated key
    -- list (gr, <leader>cr, <leader>ca, <leader>cc, gI, gy), so they go.
    -- gO (document symbols) and <C-S> (signature help) do not collide and stay.
    for _, lhs in ipairs({ "grn", "gra", "grx", "grr", "gri", "grt" }) do
      pcall(vim.keymap.del, "n", lhs)
    end
    pcall(vim.keymap.del, "x", "gra")

    -- Create autocmd group for LSP configuration
    vim.api.nvim_create_autocmd("LspAttach", {
      group = vim.api.nvim_create_augroup("UserLspConfig", {}),
      callback = function(ev)
        -- =============================================================================
        -- Capability-gated keymaps (LazyVim layout)
        -- =============================================================================
        -- Navigation, code actions, codelens, rename, symbols, call hierarchy
        -- and reference jumps all live in andrew.lsp_keymaps, where each key
        -- carries the LSP method it needs and is only bound when an attached
        -- client advertises it. LspAttach fires once per client, so a second
        -- server attaching adds whatever its capabilities unlock.
        require("andrew.lsp_keymaps").on_attach(ev.buf)

        -- Default options for the buffer-local keymaps kept below
        local opts = { buffer = ev.buf, silent = true }

        -- =============================================================================
        -- Diagnostic Keybindings
        -- =============================================================================
        -- <leader>cd and the ]d/[d/]e/[e/]w/[w motions are global and live in
        -- core/keymaps.lua (LazyVim keeps them in config/keymaps.lua too) --
        -- vim.diagnostic works without an LSP client, so gating them on
        -- LspAttach only made them unavailable where they still do something.

        -- Show all diagnostics in current buffer (fzf-lua). No LazyVim
        -- counterpart -- it routes buffer diagnostics through Trouble instead.
        opts.desc = "Show buffer diagnostics"
        keymap.set("n", "<leader>D", function()
          require("fzf-lua").diagnostics_document()
        end, opts)

        -- Open the rule documentation for the diagnostic under the cursor.
        --
        -- Servers that bother to publish a `codeDescription.href` (basedpyright
        -- sends one on EVERY item -- the exact anchor for the rule, e.g.
        -- .../configuration/config-files/#reportUnusedImport) hand Neovim a
        -- link it otherwise never surfaces: virtual text drops it, and even
        -- with the `format` below the float can only print it as inert text.
        -- This is the key that actually follows it.
        opts.desc = "Open diagnostic docs"
        keymap.set("n", "<leader>cH", function()
          local lnum = vim.api.nvim_win_get_cursor(0)[1] - 1
          for _, d in ipairs(vim.diagnostic.get(0, { lnum = lnum })) do
            local href = vim.tbl_get(d, "user_data", "lsp", "codeDescription", "href")
            if href then
              vim.ui.open(href)
              return
            end
          end
          vim.notify("No diagnostic documentation here", vim.log.levels.INFO)
        end, opts)

        -- =============================================================================
        -- Documentation Keybindings
        -- =============================================================================

        -- Show hover documentation (K key)
        --
        -- Plain vim.lsp.buf.hover() for EVERY filetype, Fortran included. The
        -- Fortran branch that used to live here read snippets/fortran-docs.json
        -- itself and opened its own float; the fortran-extras server now answers
        -- textDocument/hover from the same registry (andrew.fortran.lsp_hover),
        -- so nvim's own hover carries the whole feature -- and with it four
        -- things the hand-rolled float could not have:
        --
        --   * focus_id (buf.lua:79). The old float was opened `focus = false`
        --     with no id, so a 150-line intrinsic doc was shown in ~18 rows with
        --     no way to enter or scroll it. Pressing K twice now moves INTO the
        --     float.
        --   * the hover range highlight (buf.lua:167-178), which the custom path
        --     never had because it never had a range to highlight.
        --   * the correct "No information available" message instead of an error
        --     notification when no client answers.
        --   * the answer rule as a testable function rather than a keymap
        --     closure: tests/fortran_lsp_hover_spec.lua. That rule is also what
        --     fixes the JSON shadowing bug -- K on the user's own variable named
        --     `dp`, `mat` or `count` used to show a snippet's documentation,
        --     because those are keys in fortran-docs.json.
        --
        -- The `omp.best_key` + `andrew.fortran.docs` requires that used to be
        -- here are gone with it; directive lines are answered by
        -- registry.directive() inside the server.
        opts.desc = "Show documentation under cursor"
        keymap.set("n", "K", function()
          vim.b.lsp_popup_kind = "hover"
          vim.lsp.buf.hover()
        end, opts)

        -- Show signature help (Ctrl-k in INSERT mode only).
        -- Uses ty LSP for Python when available, falls back to default.
        -- gK is the same thing under LazyVim's spelling and is bound (gated on
        -- signatureHelp) in andrew.lsp_keymaps; this one stays ungated because it
        -- also carries the Python/ty branch.
        --
        -- Normal mode is deliberately NOT bound: a buffer-local n_<C-k> shadowed
        -- vim-tmux-navigator's global <C-k> (move to the window/pane above) in
        -- every LSP buffer, and normal-mode signature help is already covered by
        -- gK and <C-S>.
        --
        -- KEY OWNERSHIP: blink.cmp also wants insert-mode <C-k> (its `default`
        -- preset maps it to show_signature, and this config used to map it to
        -- scroll_documentation_up). blink applies its buffer-local maps on
        -- InsertEnter, i.e. AFTER LspAttach, so it silently won and this map was
        -- dead. plugins/blink-cmp.lua now sets `["<C-k>"] = false` to leave the
        -- key to us; blink's documentation scrolling is on <C-b>/<C-j> there.
        opts.desc = "Show signature help (ty only for Python)"
        keymap.set("i", "<C-k>", function()
          local bufnr = vim.api.nvim_get_current_buf()

          -- For Python files, try to use ty LSP for signature help
          if vim.bo[bufnr].filetype == "python" then
            local clients = vim.lsp.get_clients({ bufnr = bufnr })
            local ty_client
            for _, c in ipairs(clients) do
              if c.name == "ty" then
                ty_client = c
                break
              end
            end

            -- Use ty if available
            if ty_client then
              vim.b.lsp_popup_kind = "signature"
              -- Neovim 0.11+ vim.lsp.buf.signature_help handles the full round-trip
              vim.lsp.buf.signature_help()
              return
            end
          end

          -- Fallback: use default LSP signature help
          vim.b.lsp_popup_kind = "signature"
          vim.lsp.buf.signature_help()
        end, opts)

        -- =============================================================================
        -- LSP Group (<leader>l)
        -- =============================================================================
        -- Symbols moved to <leader>ss / <leader>sS (aliased at <leader>cs /
        -- <leader>cS) and LSP info to <leader>cl, all in andrew.lsp_keymaps.
        -- The old Trouble LSP views are gone -- both symbol keys use the
        -- fzf-lua pickers now; Trouble still owns <leader>x. What is left here
        -- has no LazyVim counterpart to match.

        -- Restart LSP server (native :lsp command, nvim 0.12+)
        opts.desc = "Restart LSP"
        keymap.set("n", "<leader>lr", "<cmd>lsp restart<CR>", opts)

        -- Toggle inlay hints (buffer-local).
        -- NOTE this duplicates <leader>uh (Snacks.toggle.inlay_hints, which is
        -- the LazyVim spelling) -- kept because it was here first.
        opts.desc = "Toggle inlay hints"
        keymap.set("n", "<leader>lh", function()
          vim.lsp.inlay_hint.enable(
            not vim.lsp.inlay_hint.is_enabled({ bufnr = ev.buf }),
            { bufnr = ev.buf }
          )
        end, opts)
      end,
    })

    -- =============================================================================
    -- Diagnostic Icons Configuration
    -- =============================================================================
    -- Define icons displayed in sign column for diagnostic severities

    local diagnostic_icons = {
      Error = "", -- Red X for errors
      Warn = "", -- Yellow triangle for warnings
      Hint = "", -- Lightbulb for hints
      Info = "", -- Blue circle for information
    }

    -- Configure diagnostic display
    vim.diagnostic.config({
      -- Sign column icons
      signs = {
        text = {
          [vim.diagnostic.severity.ERROR] = diagnostic_icons.Error,
          [vim.diagnostic.severity.WARN] = diagnostic_icons.Warn,
          [vim.diagnostic.severity.HINT] = diagnostic_icons.Hint,
          [vim.diagnostic.severity.INFO] = diagnostic_icons.Info,
        },
      },

      -- Show inline diagnostic messages.
      --
      -- The suffix exists because virtual text drops the rule name. A
      -- basedpyright warning reads "Import \"json\" is not accessed" inline,
      -- with `code = "reportUnusedImport"` sitting unused in the item -- and
      -- the code is the half you need to silence, configure or look the rule
      -- up. open_float already appends " [code]" by default (vim/diagnostic.lua,
      -- inside M.open_float); this gives virtual text the same.
      virtual_text = {
        suffix = function(d)
          return d.code and (" [" .. tostring(d.code) .. "]") or ""
        end,
      },

      -- The diagnostic float additionally shows which server said it, and the
      -- rule's documentation URL when the server published one. `format` is the
      -- only hook that can reach `codeDescription.href`: nvim parks it under
      -- user_data.lsp and renders it nowhere. <leader>cH (LspAttach block
      -- above) opens the same href.
      float = {
        source = true,
        format = function(d)
          local href = vim.tbl_get(d, "user_data", "lsp", "codeDescription", "href")
          return href and (d.message .. "\n" .. href) or d.message
        end,
      },

      -- Underline erroneous code
      underline = true,

      -- Don't update diagnostics while in insert mode (performance)
      update_in_insert = false,

      -- Sort diagnostics by severity (errors first)
      severity_sort = true,
    })

    -- =============================================================================
    -- LSP Server Configurations
    -- =============================================================================

    -- =============================================================================
    -- Server binary resolution
    -- =============================================================================
    -- Server commands used to be hardcoded to $HOME/miniconda3/bin. That path is
    -- not stable: lua-language-server had already vanished from the conda env,
    -- so lua_ls silently never attached -- nvim spawns the missing binary, the
    -- client dies, and nothing is reported unless you read :LspLog. Mason had
    -- the very same server installed the whole time.
    --
    -- Resolve instead, mason first (it is what ensure_installed actually
    -- populates), then $PATH, then the old conda location as a last resort.
    -- Servers whose binary resolves nowhere are NOT enabled, and say so once,
    -- rather than failing invisibly.
    local mason_bin = vim.fn.stdpath("data") .. "/mason/bin/"

    ---@param candidates string[]
    ---@return string|nil
    local function first_executable(candidates)
      for _, path in ipairs(candidates) do
        if path and path ~= "" and vim.fn.executable(path) == 1 then
          return path
        end
      end
      return nil
    end

    --- Candidate list for a server binary: mason, then PATH, then conda.
    ---@param name string
    ---@return string|nil
    local function resolve_bin(name)
      return first_executable({
        mason_bin .. name,
        vim.fn.exepath(name),
        vim.fn.expand("$HOME/miniconda3/bin/" .. name),
      })
    end

    -- =============================================================================
    -- Lua Language Server (lua_ls)
    -- =============================================================================
    -- Used for Neovim configuration and Lua development.
    -- Provided by mason (`lua_ls` is in mason.lua's ensure_installed).

    local lua_ls_bin = resolve_bin("lua-language-server")

    vim.lsp.config("lua_ls", {
      -- nil leaves lspconfig's own default cmd in place; the enable guard
      -- below stops us starting a server we could not find.
      cmd = lua_ls_bin and { lua_ls_bin } or nil,
      settings = {
        Lua = {
          -- Use LuaJIT runtime (Neovim's Lua runtime)
          runtime = { version = "LuaJIT" },

          -- Recognize 'vim' as a global variable. Assignment counts are
          -- luacheck's (W221, W531/W532), as in Helix's languages.toml.
          diagnostics = {
            globals = { "vim" },
            disable = { "unbalanced-assignments", "redundant-value" },
          },

          -- Configure workspace library paths.
          --
          -- Only Neovim's own runtime Lua ($VIMRUNTIME/lua, 186 files), as
          -- Helix's languages.toml sets it (tests/lsp_server_config_spec.lua
          -- fails when they differ); lazydev adds the same directory. It used
          -- to be vim.api.nvim_get_runtime_file("", true), which handed lua_ls
          -- every runtime directory to index (~4586 files) -- hover returned
          -- "Workspace loading" for roughly 30 seconds after opening any Lua
          -- buffer. lazydev.nvim (a dependency of this spec, configured with
          -- `opts` above so its setup actually runs) supplies plugin
          -- libraries lazily, only for the modules a file really references.
          workspace = {
            library = { vim.env.VIMRUNTIME .. "/lua" },
            checkThirdParty = false, -- Don't prompt about third party libraries
          },

          -- Inlay hints. lua_ls emits none unless this is set, which made
          -- <leader>uh a no-op in Lua buffers -- rust_analyzer was the only
          -- server in this config actually producing hints. Values match
          -- LazyVim's lua_ls extra; hints stay OFF until the toggle turns
          -- them on (nothing calls vim.lsp.inlay_hint.enable at startup).
          hint = {
            enable = true,
            setType = false,
            paramType = true,
            paramName = "Disable",
            semicolon = "Disable",
            arrayIndex = "Disable",
          },

          -- Disable telemetry (privacy)
          telemetry = { enable = false },
        },
      },
    })

    -- =============================================================================
    -- Fortran Language Server (fortls)
    -- =============================================================================
    -- LSP for Fortran development
    -- Installed via conda: conda install -c conda-forge fortls
    -- Configured for workspace-wide diagnostics and completions

    -- fortls IGNORES initializationOptions entirely (fortls 3.2.2:
    -- langserver.py never reads them -- every option below used to sit in an
    -- init_options table and was silently discarded, including
    -- enable_code_actions, which is why the server advertised no
    -- codeActionProvider and <leader>ca was a dead key in Fortran buffers).
    -- It is configured by CLI flags and by a per-project .fortls JSON file, so
    -- the options move onto the command line.
    --
    -- Only non-default values need a flag: the store_true flags cannot express
    -- "false", so autocomplete_no_snippets / disable_diagnostics (both false)
    -- and pp_defs ({}) are simply omitted -- omitting them IS setting them
    -- false. lowercase_intrinsics used to be omitted for the same reason and is
    -- now passed deliberately; see below.
    local fortls_bin = resolve_bin("fortls")

    local fortls_cmd = {
      fortls_bin or "fortls",
      -- MUST come first and MUST stay: fortls 3.2.2's serve_initialize() calls
      -- _update_version_pypi(), a BLOCKING urlopen to pypi.org, before
      -- workspace_init. On a machine that cannot reach pypi (offline, proxied,
      -- firewalled) that call never completes, so `initialize` never returns
      -- and the client sits in (pending) forever -- no completions, no hover,
      -- no diagnostics. It also stops fortls installing new versions of itself.
      "--disable_autoupdate",
      "--hover_signature", -- Show function signatures in hover
      "--autocomplete_no_prefix", -- Don't filter completions by prefix
      "--use_signature_help", -- Signature help for subroutines/functions
      "--enable_code_actions", -- Advertise codeActionProvider (experimental upstream)
      "--incremental_sync", -- Incremental document sync
      "--notify_init", -- Notify when the workspace scan completes
      "--hover_language",
      "fortran", -- Fence tag the markdown injection knows (default fortran90)
      "--max_line_length",
      "132", -- Standard Fortran free-form line length
      "--max_comment_line_length",
      "132",
      "--pp_suffixes",
      ".h", -- Treat .h as preprocessor includes
      -- Not cosmetic: it is completion-list dedupe. With
      -- --autocomplete_no_prefix above, fortls returns ALL 49 intrinsics on
      -- every completion request regardless of what has been typed, and it
      -- returns them in BOTH cases -- `size` and `SIZE` are two separate items.
      -- blink.cmp concatenates the item lists of every attached client with no
      -- dedupe at all (blink.cmp sources/lsp/init.lua), so those pairs both
      -- survive into the menu and the user picks between two identical entries
      -- 49 times. Lowercasing collapses each pair to one.
      "--lowercase_intrinsics",
    }

    -- Point fortls at whatever supplies mpif.h. This project includes it in
    -- 229 files and it ships with the MPI installation, so without this the
    -- server resolves none of it.
    --
    -- Done as a CLI flag rather than a .fortls file on purpose: fortls 3.2.2
    -- does expose `--include_dirs`, and a .fortls would mean writing config
    -- into the user's research tree, which this repo has no business doing.
    -- Keep expectations low -- the earlier capability audit found
    -- `--incl_suffixes .h` resolved only 4 of 192 names -- but mpif.h is a
    -- flat list of PARAMETERs, which is the shape fortls handles best.
    do
      local ok_mpi, mpi = pcall(require, "andrew.fortran.mpi")
      if ok_mpi then
        local dirs = mpi.include_dirs()
        if #dirs > 0 then
          table.insert(fortls_cmd, "--include_dirs")
          for _, d in ipairs(dirs) do
            table.insert(fortls_cmd, d)
          end
        end
      end
    end

    -- Diagnostics: like basedpyright beside ty and ruff, fortls reports ONLY the
    -- check nothing else here has -- the same filter Helix runs it behind
    -- (~/.config/helix/servers/lsp-diagnostic-filter.py). fortls cannot switch
    -- its checks off one by one, so its publishDiagnostics handler drops the
    -- rest. Kept: `Variable "x" masks variable in parent scope` (a local
    -- hiding a host-associated variable; no gfortran or fortitude equivalent).
    -- Dropped: scope/END errors, declared twice, missing declarations, module
    -- not found (fortran_compiler) and line too long (fortitude S001).
    local FORTLS_KEPT_DIAGNOSTICS = { "masks variable in parent scope" }

    ---@param err lsp.ResponseError?
    ---@param result lsp.PublishDiagnosticsParams
    ---@param ctx lsp.HandlerContext
    local function fortls_publish_diagnostics(err, result, ctx)
      if result and result.diagnostics then
        result.diagnostics = vim.tbl_filter(function(d)
          for _, kept in ipairs(FORTLS_KEPT_DIAGNOSTICS) do
            if d.message:find(kept, 1, true) then
              return true
            end
          end
          return false
        end, result.diagnostics)
      end
      return vim.lsp.handlers["textDocument/publishDiagnostics"](err, result, ctx)
    end

    vim.lsp.config("fortls", {
      cmd = fortls_cmd,
      capabilities = capabilities,
      handlers = { ["textDocument/publishDiagnostics"] = fortls_publish_diagnostics },
      -- Supported Fortran file types
      filetypes = { "fortran", "fortran_fixed", "fortran_free", "f90", "f95" },
      -- Root directory detection: look for .git, .fortls, or code/ directory
      -- Note: Makefile is inside code/, so we don't use it as a root marker
      root_markers = { ".git", ".fortls", "code" },
      -- Workspace scanning stays per-project: create a .fortls JSON file in the
      -- project root for source_dirs/include_dirs, e.g.
      --   { "source_dirs": ["code"], "include_dirs": ["code"] }
    })

    -- =============================================================================
    -- Fortran linter: fortitude
    -- =============================================================================
    -- The ruff of the Fortran split (fortran_compiler below is ty, fortls is
    -- basedpyright, andrew.fortran.lsp adds the checks none of them has).
    -- conda's binary, the one Helix runs; it reads initializationOptions.settings
    -- as ruff does. Helix's settings exactly (tests/lsp_server_config_spec.lua
    -- fails when they drift). Its S233 (preview) owns keyword case, lowercase:
    -- andrew.fortran.case checks only what S233 does not (procedure, unit and
    -- dotted-operator names). A project's own fortitude.toml / fpm.toml wins
    -- (filesystemFirst).
    local fortitude_bin = resolve_bin("fortitude")

    vim.lsp.config("fortitude", {
      cmd = fortitude_bin and { fortitude_bin, "server" } or nil,
      capabilities = capabilities,
      filetypes = { "fortran", "fortran_fixed", "fortran_free", "f90", "f95" },
      -- Free form only, as in Helix, whose fortran-fixed language (.f .for
      -- .ftn .f77) runs no fortitude: fortitude parses free-form source.
      root_dir = function(bufnr, on_dir)
        if not require("andrew.fortran.scan").is_fixed(bufnr) then
          on_dir(vim.fs.root(bufnr, { "fpm.toml", "fortitude.toml", ".fortitude.toml", ".git" }))
        end
      end,
      init_options = {
        settings = {
          configurationPreference = "filesystemFirst",
          lineLength = 132, -- the standard's free-form limit; the only line-length check
          check = {
            preview = true,
            extendSelect = {
              "C",
              "OB",
              "MOD",
              "PORT",
              "FORT",
              "S211",
              "S212", -- one module per file; no program beside a module
              "S221", -- functions declare a `result` variable
              "S901",
              "S902", -- too complex / too many arguments (thresholds below)
              "S251",
              "S252",
              "S253",
              "S254",
              "S255", -- useless `return`; `else` after return/cycle/exit/stop
              "S082", -- one statement per line
              "S263", -- arrays as `a(:)`, never `dimension(:) :: a`
            },
            -- syntax errors and kindless real literals (-Wconversion-extra) are gfortran's
            ignore = { "E001", "C021" },
          },
          configuration = {
            check = {
              complexity = { ["max-complexity"] = 10, ["max-args"] = 5 },
              ["inconsistent-dimensions"] = { ["prefer-attribute"] = "never" },
            },
          },
        },
      },
    })

    -- =============================================================================
    -- Fortran compiler diagnostics: fortran_compiler
    -- =============================================================================
    -- The ty of the Fortran split: Helix's own server
    -- (~/.config/helix/servers/fortran-compiler.py), started with Helix's
    -- command and initializationOptions, so both editors get the same compiler
    -- warnings from the same flags. tests/lsp_server_config_spec.lua fails when
    -- the command or the settings drift from [language-server.fortran-compiler].
    --
    -- It replaced nvim-lint's gfortran, which could not be made equal by
    -- copying flags alone. With Helix's -Wimplicit-procedure, every MPI call
    -- in a file that INCLUDEs mpif.h is a warning that fortitude's OB201
    -- already reports once; the server drops those. A `use` of a project
    -- module was a fatal "cannot open module file" until that module had been
    -- compiled; the server compiles the modules a file uses first, into a
    -- cache under ~/.cache/helix/fortran-compiler/, where nvim-lint's
    -- -fsyntax-only run left .mod files in the project. It also picks the
    -- compiler (`compilers`: Intel MPI, then OpenMPI's mpifort, then gfortran)
    -- and tags unused names "unnecessary" itself.
    --
    -- It compiles the file ON DISK, on open and on save: an unsaved edit is
    -- not checked until it is written (as with nvim-lint before it).
    -- <leader>Ll and <leader>Lw (linting.lua) re-run it.
    local fortran_compiler_cmd = {
      vim.fn.expand("$HOME/miniconda3/bin/python3"),
      vim.fn.expand("$HOME/.config/helix/servers/fortran-compiler.py"),
    }

    vim.lsp.config("fortran_compiler", {
      cmd = fortran_compiler_cmd,
      capabilities = capabilities,
      filetypes = { "fortran", "fortran_fixed", "fortran_free", "f90", "f95" },
      -- Helix's `roots` for Fortran, plus its implicit .git. Only the
      -- fallback: the server finds each file's project itself (the nearest
      -- .fortls, code, fpm.toml or .git), adds -I<root> and keys its module
      -- cache by it.
      root_markers = { ".git", ".fortls", "code" },
      init_options = {
        -- Pinned, as in Helix: /usr/bin/mpifort is installed too.
        compilers = {
          "/opt/intel/oneapi/mpi/latest/bin/mpiifx",
          vim.fn.expand("$HOME/miniconda3/bin/mpifort"),
          vim.fn.expand("$HOME/miniconda3/bin/gfortran"),
        },
        flags = {
          gnu = {
            "-Wall",
            "-Wextra", -- unused parameters and dummies, compare-reals
            "-Wconversion", -- implicit narrowing (REAL -> INTEGER, REAL(8) -> REAL(4))
            "-Wconversion-extra", -- kindless literals and mixed-mode arithmetic
            "-Wrealloc-lhs", -- allocatable assigned without bounds (CP2K, ECMWF rule L8)
            "-Wimplicit-procedure", -- call to a procedure with no interface (a typo'd name)
            "-Wcharacter-truncation",
            "-Wsurprising",
            "-Wintrinsic-shadow",
            "-Wno-tabs", -- fortitude PORT031
            "-Wno-do-subscript", -- ignores the IF guards inside the loop: false positives only
            "-fopenmp", -- check !$omp directives instead of skipping them as comments
            "-fallow-argument-mismatch", -- F77 MPI calls are typeless
          },
          intel = {
            "-warn",
            "all,nodeclarations", -- declarations: fortitude C001
            "-qopenmp",
          },
        },
      },
      -- <leader>Lw waits for this to know when a file it opened was checked.
      handlers = {
        ["textDocument/publishDiagnostics"] = function(err, result, ctx)
          vim.lsp.handlers["textDocument/publishDiagnostics"](err, result, ctx)
          vim.api.nvim_exec_autocmds("User", {
            pattern = "FortranCompilerChecked",
            data = { uri = result and result.uri },
            modeline = false,
          })
        end,
      },
    })

    -- =============================================================================
    -- Python: ty, ruff, basedpyright -- one job each
    -- =============================================================================
    -- The same split as Helix (~/.config/helix/languages.toml, Python section);
    -- tests/lsp_server_config_spec.lua fails when the settings below drift from
    -- it. No check is reported by two servers:
    --
    --   ty           type checking (the stricter rule set below) and every
    --                editor feature: hover, completion, goto, references,
    --                rename, signature help, inlay hints
    --   ruff         imports, linting; `ruff format` runs from conform
    --   basedpyright ONLY the checks ty and ruff do not have (the overrides
    --                below), plus the quick fixes that silence them
    --
    -- Rule mapping between the three: https://docs.astral.sh/ty/coming-from-mypy-or-pyright/
    -- ty and ruff are mason's; the stock lsp/ty.lua and lsp/ruff.lua supply cmd
    -- and root markers, and these calls merge settings into them.

    -- ty: the "even stricter" configuration from the page above, minus the
    -- three rules it warns have many false positives (division-by-zero,
    -- possibly-missing-attribute, possibly-missing-import). Inline settings
    -- override a project's own [tool.ty] / ty.toml. Sent as
    -- initializationOptions, as Helix sends them; there ty takes
    -- `configuration` directly (nested under `ty` it rejects them as unknown).
    vim.lsp.config("ty", {
      init_options = {
        configuration = {
          rules = {
            ["blanket-ignore-comment"] = "error",
            ["dynamic-function-decorator-return"] = "error",
            ["missing-type-argument"] = "error",
            ["possibly-unresolved-reference"] = "warn",
            ["unsound-assignment"] = "error",
            ["unsound-return"] = "error",
            ["unsound-yield"] = "error",
            ["unsupported-dynamic-base"] = "warn",
            -- Off by default; these two cover basedpyright's
            -- reportImplicitOverride and reportInvalidCast.
            ["missing-override-decorator"] = "warn",
            ["disjoint-cast"] = "error",
          },
          analysis = {
            ["strict-equality-semantics"] = true,
            ["strict-generic-narrowing"] = true,
            -- Infer return types of unannotated functions. Off, every call
            -- to one is Unknown and nothing downstream of it is checked.
            ["return-type-inference"] = "always",
          },
        },
      },
    })

    -- ruff reads initializationOptions.settings, not workspace/configuration.
    -- The rule set (preview, plus I, ANN, PYI, PGH003) is ~/.config/ruff/ruff.toml,
    -- which ruff uses only where the project has no ruff config of its own; a
    -- project's config replaces it entirely. Here only the split with ty, which
    -- holds in every project: editorFirst applies these after the project's rules.
    vim.lsp.config("ruff", {
      init_options = {
        settings = {
          configurationPreference = "editorFirst",
          showSyntaxErrors = false, -- ty reports them
          lint = {
            -- ty owns both: F821 undefined-name is its unresolved-reference;
            -- F841 unused-variable is its "`x` is unused" hint, which cannot
            -- be switched off and also covers dead stores and parameters.
            ignore = { "F821", "F841" },
          },
        },
      },
    })

    -- basedpyright: pip-installed into conda (`pip install -U basedpyright`),
    -- the same binary Helix runs. Every rule is off except those with no ty or
    -- ruff equivalent; a project's pyrightconfig.json or [tool.basedpyright]
    -- replaces these settings.
    local basedpyright_bin = resolve_bin("basedpyright-langserver")

    --- What basedpyright may serve: diagnostics (pushed, so they need no
    --- capability) and code actions, the `# pyright: ignore[rule]` fixes. Helix
    --- does the same with `only-features`. Everything else is ty's; leaving it
    --- advertised gave two hovers, two completion lists and two sets of
    --- definitions.
    local BASEDPYRIGHT_KEPT_CAPABILITIES = {
      "positionEncoding",
      "textDocumentSync",
      "codeActionProvider",
      "executeCommandProvider",
      "workspace",
    }

    -- Its parse errors cannot be switched off and repeat ty's invalid-syntax.
    -- Every rule diagnostic carries a `report…` code and parse errors none, so
    -- only coded ones pass -- the filter Helix runs it behind
    -- (servers/lsp-diagnostic-filter.py --keep-code '^report').
    local BASEDPYRIGHT_KEPT_CODE = "^report"

    ---@param err lsp.ResponseError?
    ---@param result lsp.PublishDiagnosticsParams
    ---@param ctx lsp.HandlerContext
    local function basedpyright_publish_diagnostics(err, result, ctx)
      if result and result.diagnostics then
        result.diagnostics = vim.tbl_filter(function(d)
          return type(d.code) == "string" and d.code:find(BASEDPYRIGHT_KEPT_CODE) ~= nil
        end, result.diagnostics)
      end
      return vim.lsp.handlers["textDocument/publishDiagnostics"](err, result, ctx)
    end

    vim.lsp.config("basedpyright", {
      cmd = basedpyright_bin and { basedpyright_bin, "--stdio" } or nil,
      handlers = { ["textDocument/publishDiagnostics"] = basedpyright_publish_diagnostics },
      on_init = function(client)
        local kept = {}
        for _, key in ipairs(BASEDPYRIGHT_KEPT_CAPABILITIES) do
          kept[key] = client.server_capabilities[key]
        end
        client.server_capabilities = kept
      end,
      settings = {
        basedpyright = {
          -- Its greyed-out unused/deprecated hints repeat ruff F401 and ty's
          -- unused and `deprecated` hints; ruff organizes imports.
          disableTaggedHints = true,
          disableOrganizeImports = true,
          analysis = {
            typeCheckingMode = "off",
            diagnosticMode = "openFilesOnly",
            -- The ty issue each rule waits on. Not here: reportUnreachable,
            -- as ty already greys out unreachable code.
            diagnosticSeverityOverrides = {
              reportMatchNotExhaustive = "error", -- ty #1060
              reportUninitializedInstanceVariable = "warning", -- ty #2954
              reportTypedDictNotRequiredAccess = "error", -- ty #2810
              reportPropertyTypeMismatch = "error", -- ty #3633
              reportInconsistentConstructor = "error", -- ty #3651
              reportUnhashable = "error", -- ty #3781
              reportOverlappingOverload = "error", -- ty #103
              reportInvalidTypeVarUse = "warning", -- ty #1017
              reportPrivateImportUsage = "error", -- ty #200 (runtime files)
              reportPrivateLocalImportUsage = "error", -- basedpyright-only
              reportImplicitRelativeImport = "error", -- basedpyright-only
              reportImplicitAbstractClass = "error", -- basedpyright-only
              reportInvalidAbstractMethod = "error", -- basedpyright-only
              reportEmptyAbstractUsage = "error", -- basedpyright-only
              reportUnusedClass = "warning", -- no ty/ruff rule
              reportUnusedFunction = "warning", -- no ty/ruff rule
            },
          },
        },
      },
    })

    -- =============================================================================
    -- Ctags LSP
    -- =============================================================================
    -- universal-ctags wrapped in an LSP: completion, go-to-definition and
    -- document symbols from a flat ctags index. No types, no diagnostics, and
    -- (see the filetypes note below) no cross-file results.
    -- Install: :MasonInstall ctags-lsp   (prebuilt release binary, no Go needed)
    -- Requires: universal-ctags (conda install -c conda-forge universal-ctags)

    local ctags_lsp_bin = resolve_bin("ctags-lsp")

    local ctags_bin = resolve_bin("ctags")

    vim.lsp.config("ctags_lsp", {
      -- Resolved rather than hardcoded: mason installs it to
      -- ~/.local/share/nvim/mason/bin/ctags-lsp, which is where it is on this
      -- machine, but the guard below still leaves the server disabled rather
      -- than spawning a missing binary on every C/C++ buffer elsewhere.
      cmd = ctags_lsp_bin and { ctags_lsp_bin, "--ctags-bin", ctags_bin or "ctags" } or nil,
      capabilities = capabilities,
      -- C/C++ ONLY. Do not add Fortran here.
      --
      -- Fortran was tried on 2026-09-06 and reverted the same day. Two measured
      -- reasons, both against ctags-lsp v0.11.0:
      --
      -- 1. It cannot do the job the old comment on this block claimed ("C header
      --    completions for Fortran ISO_C_BINDING interop"). It scopes results to
      --    tags from the CURRENT FILE. On a project holding code/mylib.h +
      --    code/interop.f90 with a tags file covering both, completing "inter"
      --    inside interop.f90 returns `interop` (defined in that file) while
      --    completing "my_" returns NOTHING, though my_compute_total is in that
      --    same tags file. workspace/symbol returns 0 in every configuration
      --    tried, with and without --tagfile. Cross-file results are not a
      --    feature of this server.
      --
      -- 2. Everything it DID contribute to a Fortran buffer duplicated fortls.
      --    Both answered textDocument/documentSymbol with the same three names,
      --    so <leader>ss / <leader>cs listed every subroutine TWICE, and it
      --    added a duplicate completion item on top of fortls's own.
      --
      -- For real interop completion, open the C headers in their own buffers
      -- (where this server does work), or use clangd with a compile database.
      filetypes = { "c", "cpp" },
      root_markers = { ".git", ".fortls", "code", "tags" },
    })

    -- =============================================================================
    -- Shell, C/C++, TypeScript/JavaScript: Helix's servers, Helix's settings
    -- =============================================================================
    -- Each block carries its [language-server.*] table from
    -- ~/.config/helix/languages.toml (command and settings);
    -- tests/lsp_server_config_spec.lua fails when one drifts. The binaries are
    -- the ones Helix pins, not whatever comes first on $PATH.

    -- bash-language-server: every shell diagnostic is ShellCheck's, run by the
    -- server with ~/.config/shellcheckrc (enable=all but SC2250; a project's
    -- .shellcheckrc wins) through Helix's servers/shellcheck-in-script-dir.sh,
    -- which runs it from the script's directory so the nearest .shellcheckrc
    -- above the script applies (the server pipes the buffer from nvim's cwd).
    -- conform formats with shfmt. The stock filetypes (sh, bash) leave zsh out,
    -- as Helix's `zsh` language does. The stock config's globPattern (no
    -- recursive scan of $HOME) is kept.
    local bashls_cmd = { mason_bin .. "bash-language-server", "start" }
    vim.lsp.config("bashls", {
      cmd = bashls_cmd,
      settings = {
        bashIde = {
          shellcheckPath = vim.fn.expand("$HOME/.config/helix/servers/shellcheck-in-script-dir.sh"),
        },
      },
    })

    -- clangd: compiler warnings (-Wall -Wextra from ~/.clangd, which a project's
    -- .clangd overrides) and clang-tidy with ~/.clang-tidy (a project's
    -- .clang-tidy wins), both inside clangd; conform formats with clang-format.
    -- Behind Helix's servers/lsp-diagnostic-filter.py: where a compiler warning
    -- and a clang-tidy check report the same finding at one position (memset's
    -- pair: on one line), the `--drop-duplicate DROPPED=KEPT` pairs drop the
    -- second report (neither check can be switched off: each finds cases the
    -- other misses).
    local clangd_cmd = {
      vim.fn.expand("$HOME/miniconda3/bin/python3"),
      vim.fn.expand("$HOME/.config/helix/servers/lsp-diagnostic-filter.py"),
      "--drop-duplicate",
      "bugprone-assignment-in-selection-statement=-Wparentheses",
      "--drop-duplicate",
      "misc-redundant-expression=-Wtautological-compare",
      "--drop-duplicate",
      "bugprone-unused-return-value=-Wunused-result",
      "--drop-duplicate",
      "bugprone-standalone-empty=-Wunused-result",
      "--drop-duplicate",
      "bugprone-unused-return-value=bugprone-standalone-empty",
      "--drop-duplicate",
      "-Wsizeof-pointer-div=bugprone-sizeof-expression",
      "--drop-duplicate-on-line",
      "bugprone-suspicious-memset-usage=-Wmemset-transposed-args",
      "--drop-duplicate",
      "-Winconsistent-missing-override=modernize-use-override",
      "--",
      mason_bin .. "clangd",
      "--clang-tidy",
    }
    vim.lsp.config("clangd", { cmd = clangd_cmd })

    -- typescript-language-server: type errors (tsc) and the editor features.
    -- ignoredCodes drops tsc's unused, "await has no effect" and unchecked-JS
    -- "did you mean" hints, which ESLint reports (languages.toml lists each
    -- code and its rule).
    local ts_ls_cmd =
      { vim.fn.expand("$HOME/miniconda3/bin/typescript-language-server"), "--stdio" }
    ---@type table<string, boolean|string>
    local ts_inlay_hints = {
      includeInlayParameterNameHints = "all",
      includeInlayParameterNameHintsWhenArgumentMatchesName = true,
      includeInlayFunctionParameterTypeHints = true,
      includeInlayVariableTypeHints = true,
      includeInlayPropertyDeclarationTypeHints = true,
      includeInlayFunctionLikeReturnTypeHints = true,
      includeInlayEnumMemberValueHints = true,
    }
    vim.lsp.config("ts_ls", {
      cmd = ts_ls_cmd,
      settings = {
        diagnostics = { ignoredCodes = { 2570, 6133, 6138, 6192, 6196, 6198, 6199, 6205, 80007 } },
        typescript = { inlayHints = ts_inlay_hints },
        javascript = { inlayHints = vim.deepcopy(ts_inlay_hints) },
      },
    })

    -- ESLint, behind Helix's proxy (servers/eslint-fallback-config.py): a file
    -- with no ESLint config above it is linted with
    -- ~/.config/eslint/eslint.config.mjs and that directory's ESLint; a
    -- project's own config and ESLint are left alone. The proxy rewrites
    -- nvim's workspace/configuration answers, built from `settings`. The
    -- server only answers pull diagnostics (textDocument/diagnostic), which nvim
    -- sends. Every file attaches, so the stock root_dir (which skips a file
    -- with no ESLint config of its own) is replaced. `format = false`: Prettier
    -- formats, as in Helix, where the setting is absent.
    local eslint_cmd = {
      vim.fn.expand("$HOME/miniconda3/bin/python3"),
      vim.fn.expand("$HOME/.config/helix/servers/eslint-fallback-config.py"),
      "--config",
      vim.fn.expand("$HOME/.config/eslint/eslint.config.mjs"),
      "--",
      mason_bin .. "vscode-eslint-language-server",
      "--stdio",
    }
    vim.lsp.config("eslint", {
      cmd = eslint_cmd,
      root_dir = function(bufnr, on_dir)
        local lockfiles =
          { "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lockb", "bun.lock" }
        on_dir(
          vim.fs.root(bufnr, { lockfiles, { ".git" } })
            or vim.fs.dirname(vim.api.nvim_buf_get_name(bufnr))
        )
      end,
      settings = {
        validate = "on",
        experimental = { useFlatConfig = false },
        rulesCustomizations = {},
        run = "onType",
        problems = { shortenToSingleLine = false },
        nodePath = "",
        codeAction = {
          disableRuleComment = { enable = true, location = "separateLine" },
          showDocumentation = { enable = true },
        },
        workingDirectory = { mode = "location" },
        format = false,
      },
    })

    -- =============================================================================
    -- Enable LSP Servers
    -- =============================================================================
    -- Activate the configured LSP servers for appropriate file types

    -- Servers with an explicit cmd are only enabled when that binary actually
    -- resolved. Enabling one that did not is the failure mode this replaces:
    -- nvim spawns it, the client dies immediately, and the only trace is
    -- :LspLog.
    local missing = {}

    ---@param server string
    ---@param bin string|nil
    ---@param label string
    local function enable_if(server, bin, label)
      if bin then
        vim.lsp.enable(server)
      else
        missing[#missing + 1] = label
      end
    end

    --- `cmd[1]` when it runs and every absolute path among its arguments
    --- exists, else nil.
    ---@param cmd string[]
    ---@return string?
    local function runnable(cmd)
      if vim.fn.executable(cmd[1]) ~= 1 then
        return nil
      end
      for i = 2, #cmd do
        if cmd[i]:sub(1, 1) == "/" and vim.fn.filereadable(cmd[i]) ~= 1 then
          return nil
        end
      end
      return cmd[1]
    end

    enable_if("lua_ls", lua_ls_bin, "lua-language-server (:MasonInstall lua-language-server)")
    -- fortls has an explicit cmd (the flag list above), so it belongs under the
    -- same guard as lua_ls/ctags_lsp. It used to be enabled unconditionally,
    -- which is precisely the invisible failure this block exists to stop: with
    -- no fortls installed nvim spawned "fortls", the client died, and every
    -- Fortran buffer opened with no diagnostics and no explanation.
    enable_if("fortls", fortls_bin, "fortls (conda install -c conda-forge fortls)")
    enable_if("fortitude", fortitude_bin, "fortitude (conda install -c conda-forge fortitude)")
    enable_if(
      "fortran_compiler",
      runnable(fortran_compiler_cmd),
      "fortran_compiler (~/.config/helix/servers/fortran-compiler.py, conda python3)"
    )
    enable_if("basedpyright", basedpyright_bin, "basedpyright (pip install -U basedpyright)")
    enable_if(
      "ctags_lsp",
      ctags_lsp_bin,
      "ctags-lsp (go install github.com/netmute/ctags-lsp@latest)"
    )
    enable_if(
      "bashls",
      runnable(bashls_cmd),
      "bash-language-server (:MasonInstall bash-language-server shellcheck shfmt)"
    )
    enable_if("clangd", runnable(clangd_cmd), "clangd (:MasonInstall clangd)")
    enable_if(
      "ts_ls",
      runnable(ts_ls_cmd),
      "typescript-language-server (npm install -g typescript typescript-language-server)"
    )
    enable_if(
      "eslint",
      runnable(eslint_cmd),
      "eslint (:MasonInstall eslint-lsp; ~/.config/helix/servers/eslint-fallback-config.py)"
    )
    -- Note: rust_analyzer is handled by rustaceanvim plugin

    -- Servers with no settings of their own, started with lspconfig's stock
    -- lsp/<name>.lua. Each is enabled when mason has installed its binary --
    -- the rule mason-lspconfig's automatic_enable applied before it was
    -- removed (see mason.lua), kept as-is so the set of attached clients did
    -- not change. Mason's directory ONLY, not resolve_bin(): conda also ships
    -- a `ruff`, and finding that one would start a ruff client on machines
    -- that never had it. A server installed mid-session needs a restart.
    local MASON_MANAGED_SERVERS = {
      emmet_ls = "emmet-ls",
      prismals = "prisma-language-server",
      ruff = "ruff",
      ty = "ty",
    }
    for server, binary in pairs(MASON_MANAGED_SERVERS) do
      if vim.fn.executable(mason_bin .. binary) == 1 then
        vim.lsp.enable(server)
      end
    end

    if #missing > 0 then
      vim.schedule(function()
        vim.notify(
          "LSP: server binary not found, left disabled:\n  " .. table.concat(missing, "\n  "),
          vim.log.levels.WARN
        )
      end)
    end

    -- =============================================================================
    -- Ctags LSP Commands
    -- =============================================================================
    vim.api.nvim_create_user_command("CtagsLspRestart", function()
      for _, client in ipairs(vim.lsp.get_clients({ name = "ctags_lsp" })) do
        client:stop()
      end
      vim.defer_fn(function()
        vim.cmd("edit") -- Reopen buffer to trigger LSP attach
        vim.notify("Ctags LSP restarted", vim.log.levels.INFO)
      end, 100)
    end, { desc = "Restart ctags LSP server" })

    vim.api.nvim_create_user_command("CtagsLspInfo", function()
      local clients = vim.lsp.get_clients({ name = "ctags_lsp" })
      if #clients > 0 then
        local client = clients[1]
        -- NOT the OS pid: vim.lsp.rpc.PublicClient exposes only
        -- request/notify/is_closing/terminate on nvim 0.12.5 (runtime
        -- lua/vim/lsp/rpc.lua:515-528), so the old `client.rpc.pid` was always
        -- nil and this command could ONLY ever print "PID: unknown". Report the
        -- two facts that are actually observable instead.
        local closing = client.rpc and client.rpc.is_closing and client.rpc.is_closing()
        vim.notify(
          string.format(
            "Ctags LSP active\nRoot: %s\nClient id: %d\nRPC: %s",
            client.config.root_dir or "unknown",
            client.id,
            closing and "closing" or "open"
          ),
          vim.log.levels.INFO
        )
      else
        vim.notify("Ctags LSP not running", vim.log.levels.WARN)
      end
    end, { desc = "Show ctags LSP info" })

    -- Initialize Fortran custom syntax highlighting
    require("andrew.fortran").setup()
  end,
}
